"""Prepares a fresh Telegram-iOS checkout for our build: patch.py <source dir>.

Every edit checks that the source still looks as expected and stops the build otherwise.
"""
import pathlib, plistlib, re, shutil, subprocess, sys, tempfile, datetime

HERE = pathlib.Path(__file__).resolve().parent
SRC = pathlib.Path(sys.argv[1]).resolve()
NAME = "След"
OLD_ID, BUNDLE_ID = "ph.telegra.Telegraph", "app.sled.client"


def edit(path, old, new, count=1):
    file = SRC / path
    text = file.read_text()
    found = text.count(old)
    assert found == count, f"{path}: expected {count} of {old[:60]!r}, found {found}"
    file.write_text(text.replace(old, new))


def name_and_icon():
    build = SRC / "Telegram/BUILD"
    text, n = re.subn(r"(<key>CFBundleDisplayName</key>\s*<string>)Telegram(</string>)", rf"\g<1>{NAME}\2", build.read_text())
    assert n == 2, f"display name found {n} times, expected 2"
    build.write_text(text)
    icon = SRC / "Telegram/Telegram-iOS/Telegram.icon"
    assert (icon / "icon.json").exists(), "icon folder moved"
    shutil.rmtree(icon / "Assets")
    (icon / "Assets").mkdir()
    shutil.copy(HERE / "icon/Mark.svg", icon / "Assets/Mark.svg")
    shutil.copy(HERE / "icon/icon.json", icon / "icon.json")


def no_extensions():
    # Sideloading certificates rarely cover extra bundle ids or a shared app group.
    build = SRC / "Telegram/BUILD"
    text, n = re.subn(
        r'(extensions = select\(\{\s*":disableExtensionsSetting": \[\],\s*"//conditions:default": )\[\n\s*":ShareExtension",.*?\n    \}\),',
        r"\1[],\n    }),", build.read_text(), flags=re.S)
    assert n == 1, f"extension list found {n} times, expected 1"
    build.write_text(text)


def own_storage():
    # Keep data in the app's own container: the app group may be missing after re-signing.
    app = "submodules/TelegramUI/Sources/AppDelegate.swift"
    edit(app, "let maybeAppGroupUrl = FileManager.default.containerURL(forSecurityApplicationGroupIdentifier: appGroupName)",
         "let maybeAppGroupUrl: URL? = {\n"
         "            guard let base = FileManager.default.urls(for: .applicationSupportDirectory, in: .userDomainMask).first else { return nil }\n"
         "            let url = base.appendingPathComponent(\"sled-data\", isDirectory: true)\n"
         "            do { try FileManager.default.createDirectory(at: url, withIntermediateDirectories: true) } catch { return nil }\n"
         "            return url\n"
         "        }()")
    edit(app, '        let appGroupName = "group.\\(baseAppBundleId)"\n\n        let configuration', "\n        let configuration")
    edit(app, "        configuration.sharedContainerIdentifier = appGroupName\n", "")
    edit(app, '        let baseAppBundleId = Bundle.main.bundleIdentifier!\n\n        let configuration', "        let configuration")
    # Passcode items go to the app's default keychain group for the same reason.
    edit("submodules/PasscodeCore/Sources/Passcode.swift",
         '        #if !os(macOS)\n        query[kSecAttrAccessGroup as String] = try account.hasPrefix("biometric.") ? self.environment.privateAccessGroup() : self.environment.sharedAccessGroup()\n        #endif\n', "")
    # Nothing changes the query afterwards, and the module treats that warning as an error.
    edit("submodules/PasscodeCore/Sources/Passcode.swift",
         "    func query(_ account: String) throws -> [String: Any] {\n        var query: [String: Any] = [",
         "    func query(_ account: String) throws -> [String: Any] {\n        let query: [String: Any] = [")


def older_xcode():
    # The October source already calls one iOS 27.1 API that Xcode 26 does not know.
    import json
    if json.loads((SRC / "versions.json").read_text())["xcode"].startswith("26"):
        edit("submodules/Display/Source/WindowContent.swift",
             "            return self.eventView.reservedRegions(kind: .division).first(where: \\.isActive)?.frame\n",
             "            return nil\n")


def signing_profiles():
    # The repository ships expired placeholder profiles for the official id; make our own from them.
    base = SRC / "build-system/fake-codesigning"
    run = lambda *a, **k: subprocess.run(a, check=True, capture_output=True, **k).stdout
    with tempfile.TemporaryDirectory() as tmp:
        pem = f"{tmp}/key.pem"
        p12 = ["openssl", "pkcs12", "-in", str(base / "certs/SelfSigned.p12"), "-nodes", "-passin", "pass:", "-out", pem]
        if subprocess.run(p12, capture_output=True).returncode:
            run(*p12, "-legacy")
        files = sorted((base / "profiles").glob("*.mobileprovision"))
        assert files, "no placeholder profiles"
        for file in files:
            data = run("openssl", "smime", "-inform", "der", "-verify", "-noverify", "-in", str(file))
            profile = plistlib.loads(data.replace(OLD_ID.encode(), BUNDLE_ID.encode()))
            now = datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None, microsecond=0)
            profile["CreationDate"], profile["ExpirationDate"] = now, now + datetime.timedelta(days=360)
            plain = pathlib.Path(tmp, "profile.plist")
            plain.write_bytes(plistlib.dumps(profile))
            run("openssl", "smime", "-sign", "-nodetach", "-binary", "-outform", "der", "-signer", pem, "-inkey", pem, "-in", str(plain), "-out", str(file))


for step in (name_and_icon, no_extensions, own_storage, older_xcode, signing_profiles):
    step()
    print("ok:", step.__name__)
