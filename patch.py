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


def kept_messages():
    # Earlier texts of edited messages and messages deleted by their senders stay on this device.
    core = "submodules/TelegramCore/Sources"
    shutil.copy(HERE / "src/SledMessageAttribute.swift", SRC / core / "SyncCore/SledMessageAttribute.swift")
    edit(f"{core}/Account/AccountManager.swift",
         "    declareEncodable(EditedMessageAttribute.self, f: { EditedMessageAttribute(decoder: $0) })\n",
         "    declareEncodable(EditedMessageAttribute.self, f: { EditedMessageAttribute(decoder: $0) })\n"
         "    declareEncodable(SledMessageAttribute.self, f: { SledMessageAttribute(decoder: $0) })\n"
         "    sledMessageCarryOver = sledCarryOver\n")
    box = "submodules/Postbox/Sources/Postbox.swift"
    edit(box, "public final class Transaction {",
         "/// Set once at launch by TelegramCore: what a write over a stored message must keep from it.\n"
         "public var sledMessageCarryOver: ((Message, StoreMessage) -> StoreMessage)?\n\npublic final class Transaction {")
    edit(box, "            if case let .update(updatedMessage) = update(message) {\n                self.messageHistoryTable.updateMessage(id, message: updatedMessage,",
         "            if case let .update(proposedMessage) = update(message) {\n"
         "                let updatedMessage = sledMessageCarryOver?(message, proposedMessage) ?? proposedMessage\n"
         "                self.messageHistoryTable.updateMessage(id, message: updatedMessage,")
    edit(box, "    fileprivate func addMessages(transaction: Transaction, messages: [StoreMessage], location: AddMessagesLocation) -> [Int64: MessageId] {\n",
         "    fileprivate func addMessages(transaction: Transaction, messages: [StoreMessage], location: AddMessagesLocation) -> [Int64: MessageId] {\n"
         "        let messages = messages.map { message -> StoreMessage in\n"
         "            guard let carryOver = sledMessageCarryOver, case let .Id(id) = message.id, let index = self.messageHistoryIndexTable.getIndex(id), let stored = self.messageHistoryTable.getMessage(index) else {\n"
         "                return message\n"
         "            }\n"
         "            return carryOver(self.renderIntermediateMessage(stored), message)\n"
         "        }\n")
    replay = f"{core}/State/Sync/StateReplay+Messages.swift"
    edit(replay, "        transaction.deleteMessagesWithGlobalIds(ids, forEachMedia: { media in",
         "        let removedIds = ids.filter { id in\n"
         "            let messageIds = transaction.messageIdsForGlobalIds([id])\n"
         "            return messageIds.isEmpty || !sledMarkDeleted(transaction: transaction, ids: messageIds).isEmpty\n"
         "        }\n"
         "        transaction.deleteMessagesWithGlobalIds(removedIds, forEachMedia: { media in")
    edit(replay, "        _internal_deleteMessages(transaction: transaction, mediaBox: mediaBox, ids: ids, manualAdd",
         "        _internal_deleteMessages(transaction: transaction, mediaBox: mediaBox, ids: sledMarkDeleted(transaction: transaction, ids: ids), manualAdd")
    edit(f"{core}/State/HistoryViewStateValidation.swift",
         "_internal_deleteMessages(transaction: transaction, mediaBox: postbox.mediaBox, ids: [id])",
         "_internal_deleteMessages(transaction: transaction, mediaBox: postbox.mediaBox, ids: sledMarkDeleted(transaction: transaction, ids: [id]))", 3)
    edit(f"{core}/State/StoredMessageConfirmation.swift",
         "    var regularIds: [MessageId] = []\n    var channelIds: [MessageId] = []\n    for id in ids {\n",
         "    var regularIds: [MessageId] = []\n    var channelIds: [MessageId] = []\n    for id in sledMarkDeleted(transaction: transaction, ids: ids) {\n")

    edit("submodules/TelegramUI/Components/Chat/ChatMessageDateAndStatusNode/Sources/StringForMessageTimestampStatus.swift",
         '            dateText = "\\(authorTitle), \\(dateText)"\n        }\n    }\n    \n    return dateText\n',
         '            dateText = "\\(authorTitle), \\(dateText)"\n        }\n    }\n    \n'
         '    if message.attributes.contains(where: { ($0 as? SledMessageAttribute).map { $0.deletedAt != 0 } ?? false }) {\n'
         '        dateText = (strings.baseLanguageCode == "ru" ? "удалено " : "deleted ") + dateText\n    }\n    \n    return dateText\n')
    edit("submodules/TelegramUI/Sources/ChatInterfaceStateContextMenus.swift",
         "        var canViewStats = false\n        var canViewAuthor = false\n", (HERE / "src/menu.swift").read_text() +
         "        var canViewStats = false\n        var canViewAuthor = false\n")


def settings_screen():
    # "След Настройки" above "Уведомления и звуки", and the switches everything below asks.
    shutil.copy(HERE / "src/SledSettings.swift", SRC / "submodules/TelegramCore/Sources/SyncCore/SledSettings.swift")
    shutil.copy(HERE / "src/SledSettingsController.swift", SRC / "submodules/SettingsUI/Sources/SledSettingsController.swift")
    screen = "submodules/TelegramUI/Components/PeerInfo/PeerInfoScreen/Sources"
    edit(f"{screen}/PeerInfoScreen.swift", "    case notificationsAndSounds\n", "    case sled\n    case notificationsAndSounds\n")
    items = f"{screen}/PeerInfoSettingsItems.swift"
    edit(items, "    case shortcuts\n    case advanced\n", "    case shortcuts\n    case sled\n    case advanced\n")
    edit(items, "    let notificationsWarning: Bool\n",
         '    items[.sled]!.append(PeerInfoScreenDisclosureItem(id: 0, text: presentationData.strings.baseLanguageCode == "ru" ? "След Настройки" : "Sled Settings", icon: PresentationResourcesSettings.settings, action: {\n'
         "        interaction.openSettings(.sled)\n    }))\n    \n    let notificationsWarning: Bool\n")
    edit(f"{screen}/PeerInfoScreenSettingsActions.swift", "        case .notificationsAndSounds:\n",
         "        case .sled:\n            push(sledSettingsController(context: self.context))\n        case .notificationsAndSounds:\n")


def ghost():
    state = "submodules/TelegramCore/Sources/State"
    edit(f"{state}/ManagedAccountPresence.swift", "updateStatus(offline: .boolFalse)", "updateStatus(offline: SledSettings.isOn(.ghost) ? .boolTrue : .boolFalse)")
    edit(f"{state}/ManagedLocalInputActivities.swift",
         "            if peerId == accountPeerId {\n                return .complete()\n            }\n",
         "            if peerId == accountPeerId {\n                return .complete()\n            }\n"
         "            if SledSettings.isOn(.ghost), let activity {\n"
         "                if case .speakingInGroupCall = activity {\n                } else {\n                    return .complete()\n                }\n            }\n")

    # Reads: the local state counts as sent.
    core = f"{state}/Core/SyncCoreReadStateExecutors.swift"
    edit(core, "        let pushed = SyncCoreReadStateAnswerBox(.pushed(namespace: namespace, state: readState))\n",
         "        let pushed = SyncCoreReadStateAnswerBox(.pushed(namespace: namespace, state: readState))\n"
         "        if sledHidesReads(peer: peer) {\n            return .single(.pushed(content: pushed))\n        }\n")
    head = "private func syncCoreThreadReadPush(postbox: Postbox, network: Network, peerId: PeerId, threadId: Int64, maxId: Int32) -> Signal<SyncCoreReadStateAnswer, NoError> {\n"
    edit(core, head, head +
         "    return sledHidesReads(postbox: postbox, peerId: peerId)\n"
         "    |> mapToSignal { hidden -> Signal<SyncCoreReadStateAnswer, NoError> in\n"
         "        if hidden {\n            return .single(.pushed(content: SyncCoreReadStateAnswerBox(.threadPushed(maxId: maxId))))\n        }\n"
         "        return sledThreadReadPush(postbox: postbox, network: network, peerId: peerId, threadId: threadId, maxId: maxId)\n    }\n}\n\n" +
         head.replace("syncCoreThreadReadPush", "sledThreadReadPush"))
    old = f"{state}/SynchronizePeerReadState.swift"
    head = "private func pushPeerReadState(network: Network, postbox: Postbox, stateManager: AccountStateManager, peerId: PeerId, readState: PeerReadState) -> Signal<PeerReadState, PeerReadStateValidationError> {\n"
    edit(old, head, head +
         "    return sledHidesReads(postbox: postbox, peerId: peerId)\n"
         "    |> castError(PeerReadStateValidationError.self)\n"
         "    |> mapToSignal { hidden -> Signal<PeerReadState, PeerReadStateValidationError> in\n"
         "        if hidden {\n            return .single(readState)\n        }\n"
         "        return sledPushPeerReadState(network: network, postbox: postbox, stateManager: stateManager, peerId: peerId, readState: readState)\n    }\n}\n\n" +
         head.replace("pushPeerReadState", "sledPushPeerReadState"))
    threads = f"{state}/PendingThreadReads.swift"
    head = "private func pushThreadRead(postbox: Postbox, network: Network, item: PendingThreadReads.Item) -> Signal<Never, NoError> {\n"
    edit(threads, head, head +
         "    return sledHidesReads(postbox: postbox, peerId: PeerId(item.peerId))\n"
         "    |> mapToSignal { hidden -> Signal<Never, NoError> in\n"
         "        if hidden {\n            return postbox.transaction { transaction -> Void in\n"
         "                removePendingThreadRead(transaction: transaction, item: item)\n            }\n            |> ignoreValues\n        }\n"
         "        return sledPushThreadRead(postbox: postbox, network: network, item: item)\n    }\n}\n\n" +
         head.replace("pushThreadRead", "sledPushThreadRead"))
    consume = f"{state}/ManagedSynchronizeConsumeMessageContentsOperations.swift"
    head = "operation: SynchronizeConsumeMessageContentsOperation, once: SyncCoreOutboxAttempt? = nil) -> Signal<Void, NoError> {\n"
    edit(consume, head, head +
         "    let messageIds = sledSentConsumedIds(transaction: transaction, peerId: peerId, ids: operation.messageIds)\n"
         "    if messageIds.isEmpty {\n        return .complete()\n    }\n")
    edit(consume, "id: operation.messageIds.map { $0.id }", "id: messageIds.map { $0.id }", 2)


def copying():
    core = "submodules/TelegramCore/Sources"
    edit(f"{core}/Utils/MessageUtils.swift", "    func isCopyProtected() -> Bool {\n",
         "    func isCopyProtected() -> Bool {\n        if sledAllowsCopy(self) {\n            return false\n        }\n")
    edit(f"{core}/Utils/PeerUtils.swift", "    var isCopyProtectionEnabled: Bool {\n        switch self {\n",
         "    var isCopyProtectionEnabled: Bool {\n        if SledSettings.isOn(.allowCopy) {\n            return false\n        }\n        switch self {\n")
    flags = "cachedUserData.flags.contains(.copyProtectionEnabled) || cachedUserData.flags.contains(.myCopyProtectionEnabled)"
    edit(f"{core}/TelegramEngine/Data/PeersData.swift",
         "                if let cachedPeerData = view.cachedData as? CachedUserData {\n                    return cachedPeerData.flags.contains(.copyProtectionEnabled)\n",
         "                if SledSettings.isOn(.allowCopy) {\n                    return false\n                }\n"
         "                if let cachedPeerData = view.cachedData as? CachedUserData {\n                    return cachedPeerData.flags.contains(.copyProtectionEnabled)\n")
    ui = "submodules/TelegramUI/Sources"
    edit(f"{ui}/ChatControllerContentData.swift", f"copyProtectionEnabled = {flags}", f"copyProtectionEnabled = !SledSettings.isOn(.allowCopy) && ({flags})")
    edit(f"{ui}/ChatHistoryListNode.swift", f"isCopyProtectionEnabled = {flags}", f"isCopyProtectionEnabled = !SledSettings.isOn(.allowCopy) && ({flags})")
    edit(f"{ui}/ChatInterfaceStateContextMenus.swift", "if copyProtection == true || myCopyProtection == true {", "if copyProtection == true || (myCopyProtection == true && !SledSettings.isOn(.allowCopy)) {")
    edit(f"{ui}/StoreDownloadedMedia.swift", f"as? CachedUserData, {flags} {{", f"as? CachedUserData, !SledSettings.isOn(.allowCopy), {flags} {{")
    edit(f"{ui}/StoreDownloadedMedia.swift", "if channel.flags.contains(.copyProtectionEnabled) {", "if !SledSettings.isOn(.allowCopy) && channel.flags.contains(.copyProtectionEnabled) {")
    enqueue = f"{core}/PendingMessages/EnqueueMessage.swift"
    edit(enqueue, "        if forwardSourceId(transaction: transaction, sourceMessage: message) == nil {\n            return message\n",
         "        if forwardSourceId(transaction: transaction, sourceMessage: message) == nil || sledCopiesProtected(transaction: transaction, message: message) {\n            return message\n")
    edit(enqueue, "                            mediaReference = .standalone(media: media)\n                        }\n                    }\n                    var text = sourceMessage.text\n",
         "                            mediaReference = .standalone(media: media)\n                        }\n"
         "                    } else if sledCopiesProtected(transaction: transaction, message: sourceMessage), let media = sourceMessage.media.first {\n"
         "                        mediaReference = .message(message: MessageReference(sourceMessage), media: media)\n                    }\n                    var text = sourceMessage.text\n")


def restricted_channels():
    # Chats and messages the server marks as hidden on iOS; the 18+ mark keeps its own setting.
    edit("submodules/TelegramCore/Sources/Utils/PeerUtils.swift",
         "    func appliesTo(platform: String, contentSettings: ContentSettings) -> Bool {\n",
         "    func appliesTo(platform: String, contentSettings: ContentSettings) -> Bool {\n"
         "        if self.reason != \"sensitive\" && SledSettings.isOn(.showRestricted) {\n            return false\n        }\n")


def many_accounts():
    edit("submodules/AccountUtils/Sources/AccountUtils.swift", "maximumNumberOfAccounts = 3\n", "maximumNumberOfAccounts = 100\n")
    edit("submodules/AccountUtils/Sources/AccountUtils.swift", "maximumPremiumNumberOfAccounts = 4\n", "maximumPremiumNumberOfAccounts = 100\n")
    for path in ("SettingsUI/Sources/DeleteAccountOptionsController.swift", "SettingsUI/Sources/LogoutOptionsController.swift",
                 "TelegramUI/Components/PeerInfo/PeerInfoScreen/Sources/PeerInfoScreenSettingsActions.swift"):
        edit(f"submodules/{path}", "var maximumAvailableAccounts: Int = 3\n", "var maximumAvailableAccounts: Int = 100\n")
        edit(f"submodules/{path}", "maximumAvailableAccounts = 4\n", "maximumAvailableAccounts = 100\n", 2)


def chat_tools():
    ui = "submodules/TelegramUI/Sources"
    # Voice effect: after dictation has taken its samples, before the encoder.
    shutil.copy(HERE / "src/SledVoiceEffect.swift", SRC / ui / "SledVoiceEffect.swift")
    recorder = f"{ui}/ManagedAudioRecorder.swift"
    edit(recorder, "    private let sampleTaps = Bag<", "    private let sledVoiceEffect = SledVoiceEffect(effect: SledSettings.voiceEffect)\n    private let sampleTaps = Bag<")
    edit(recorder, "        let millisecondsPerPacket = 60\n        let encoderPacketSizeInBytes = 16000 / 1000 * millisecondsPerPacket * 2\n        \n        let currentEncoderPacket = malloc(encoderPacketSizeInBytes)!\n        defer {\n            free(currentEncoderPacket)\n        }\n        \n        var bufferOffset = 0\n",
         "        if let effect = self.sledVoiceEffect, let data = buffer.mData {\n"
         "            effect.process(data.assumingMemoryBound(to: Int16.self), count: Int(buffer.mDataByteSize) / 2)\n        }\n        \n"
         "        let millisecondsPerPacket = 60\n        let encoderPacketSizeInBytes = 16000 / 1000 * millisecondsPerPacket * 2\n        \n        let currentEncoderPacket = malloc(encoderPacketSizeInBytes)!\n        defer {\n            free(currentEncoderPacket)\n        }\n        \n        var bufferOffset = 0\n")

    # Check before sending: recordings open for review, stickers ask.
    edit(f"{ui}/Chat/ChatControllerMediaRecording.swift",
         "        var sendImmediately = false\n        if let _ = self.presentationInterfaceState.sendPaidMessageStars, case .send = action {\n",
         "        var sendImmediately = false\n        if SledSettings.isOn(.confirmSend), case .send = action {\n            updatedAction = .preview\n"
         "        } else if let _ = self.presentationInterfaceState.sendPaidMessageStars, case .send = action {\n")
    edit(f"{ui}/ChatController.swift",
         "            var attributes: [MessageAttribute] = []\n            if let query = query {\n                attributes.append(EmojiSearchQueryMessageAttribute(query: query))\n            }\n",
         (HERE / "src/sticker.swift").read_text() +
         "            var attributes: [MessageAttribute] = []\n            if let query = query {\n                attributes.append(EmojiSearchQueryMessageAttribute(query: query))\n            }\n")

    menus = f"{ui}/ChatInterfaceStateContextMenus.swift"
    forward = "                    interfaceInteraction.forwardMessages(selectAll || isImage ? messages : [message])\n                    f(.dismissWithoutContent)\n                })))\n"
    edit(menus, forward, forward + (HERE / "src/forward.swift").read_text())
    sending = f"{ui}/ChatControllerForwardMessages.swift"
    head = "    func forwardMessages(messages: [EngineRawMessage], options: ChatInterfaceForwardOptionsState? = nil, resetCurrent: Bool) {\n"
    edit(sending, head, head + "        let sledHidesAuthor = SledSettings.takeNextForwardHidesAuthor()\n")
    edit(sending, "hideNames: !hasNotOwnMessages,", "hideNames: sledHidesAuthor || !hasNotOwnMessages,", 2)
    edit(sending, "hideNames: forwardOptions?.hideNames == true,", "hideNames: sledHidesAuthor || forwardOptions?.hideNames == true,")
    edit(sending, "$0.withUpdatedForwardMessageIds(messages.map { $0.id }).withoutSelectionState()",
         "$0.withUpdatedForwardMessageIds(messages.map { $0.id }).withUpdatedForwardOptionsState(sledHidesAuthor ? ChatInterfaceForwardOptionsState(hideNames: true, hideCaptions: false, unhideNamesOnCaptionChange: false) : $0.forwardOptionsState).withoutSelectionState()")

    # Translate: always offered, and the first item of the menu.
    edit(menus, "canTranslateText(context: context, text: translationText, showTranslate: translationSettings.showTranslate,",
         "canTranslateText(context: context, text: translationText, showTranslate: translationSettings.showTranslate || SledSettings.isOn(.quickTranslate),")
    edit(menus, "                if canTranslate {\n                    actions.append(.action(ContextMenuActionItem(text: chatPresentationInterfaceState.strings.Conversation_ContextMenuTranslate,",
         "                if canTranslate {\n                    actions.insert(.action(ContextMenuActionItem(text: chatPresentationInterfaceState.strings.Conversation_ContextMenuTranslate,")
    edit(menus, "messageEntities, .translate)\n                        f(.default)\n                    })))\n",
         "messageEntities, .translate)\n                        f(.default)\n                    })), at: SledSettings.isOn(.quickTranslate) ? 0 : actions.count)\n")

    app = f"{ui}/ApplicationContext.swift"
    edit(app, "import NewsFeedSupport\n", "import NewsFeedSupport\nimport UserNotifications\n")
    anchor = "let firstMessage = messages.first {\n                if UIApplication.shared.applicationState == .active {\n"
    edit(app, anchor, "let firstMessage = messages.first {\n" + (HERE / "src/banner.swift").read_text() + "                if UIApplication.shared.applicationState == .active {\n")


def without_premium():
    # Speech and translation that run on the device itself, offered without the subscription.
    speech = "submodules/TelegramUI/Components/Chat"
    edit(f"{speech}/ChatInputDictation/Sources/ChatInputDictationModels.swift", ".allows(isPremium: context.isPremium)",
         ".allows(isPremium: context.isPremium || SledSettings.isOn(.voiceToText))")
    edit(f"{speech}/ChatMessageLocalTranscription/Sources/LocalMessageTranscription.swift",
         "ChatInputDictationModels.speechSettings.transcribesLocally(isPremium: context.isPremium)",
         "(SledSettings.isOn(.voiceToText) || ChatInputDictationModels.speechSettings.transcribesLocally(isPremium: context.isPremium))", 2)
    edit("submodules/TranslateUI/Sources/Translate.swift", "public func canTranslateChats(context: AccountContext) -> Bool {\n",
         "public func canTranslateChats(context: AccountContext) -> Bool {\n"
         "    if SledSettings.isOn(.translateChats), #available(iOS 18.0, macCatalyst 26.0, *) {\n        return true\n    }\n")
    edit("submodules/TranslateUI/Sources/ChatTranslation.swift", "        return context.engine.messages.translateMessages(messageIds: messageIdsToTranslate,",
         "        if SledSettings.isOn(.translateChats) && !context.isPremium, #available(iOS 18.0, macCatalyst 26.0, *) {\n            enableLocalIfPossible = true\n        }\n"
         "        return context.engine.messages.translateMessages(messageIds: messageIdsToTranslate,")
    ui = "submodules/TelegramUI/Sources"
    edit(f"{ui}/ChatControllerContentData.swift", "if (isPremium || maybeSuggestPremium || hasAutoTranslate) && !isHidden {",
         "if (isPremium || maybeSuggestPremium || hasAutoTranslate || SledSettings.isOn(.translateChats)) && !isHidden {")
    edit(f"{ui}/ChatHistoryListNode.swift", "if let translationState, (isPremium || autoTranslate)  &&", "if let translationState, (isPremium || autoTranslate || SledSettings.isOn(.translateChats)) &&")
    edit(f"{ui}/ChatControllerNode.swift", "isPremium: self.chatPresentationInterfaceState.isPremium,\n                        isActive: translationState.isEnabled,",
         "isPremium: self.chatPresentationInterfaceState.isPremium || SledSettings.isOn(.translateChats),\n                        isActive: translationState.isEnabled,")


def profile_id():
    file = "submodules/TelegramUI/Components/PeerInfo/PeerInfoScreen/Sources/PeerInfoProfileItems.swift"
    row = lambda pad, number, year: (
        f"{pad}if SledSettings.isOn(.profileId) {{\n"
        f"{pad}    let sledId = \"\\({number})\"\n"
        f"{pad}    items[currentPeerInfoSection]!.append(PeerInfoScreenLabeledValueItem(id: 90001, label: \"ID\", text: {year}, textColor: .primary, action: {{ _, _ in\n"
        f"{pad}        UIPasteboard.general.string = sledId\n"
        f"{pad}    }}, requestLayout: {{ animated in\n{pad}        interaction.requestLayout(animated)\n{pad}    }}))\n{pad}}}\n")
    user = ('sledRegistrationYear(userId: user.id.id._internalGetInt64Value()).map { "\\(sledId) · " + (presentationData.strings.baseLanguageCode == "ru" ? "примерно " : "about ") + $0 } ?? sledId')
    edit(file, "        if let cachedData = data.cachedData as? CachedUserData {\n            if let birthday = cachedData.birthday {\n",
         row("        ", "user.id.id._internalGetInt64Value()", user) +
         "        if let cachedData = data.cachedData as? CachedUserData {\n            if let birthday = cachedData.birthday {\n")
    edit(file, "            if let cachedData = data.cachedData as? CachedChannelData {\n                let aboutText: String?\n",
         row("            ", "channel.id.id._internalGetInt64Value()", "sledId") +
         "            if let cachedData = data.cachedData as? CachedChannelData {\n                let aboutText: String?\n")
    edit(file, "    } else if case let .legacyGroup(group) = data.peer {\n        if let cachedData = data.cachedData as? CachedGroupData {\n            let aboutText: String?\n",
         "    } else if case let .legacyGroup(group) = data.peer {\n" + row("        ", "group.id.id._internalGetInt64Value()", "sledId") +
         "        if let cachedData = data.cachedData as? CachedGroupData {\n            let aboutText: String?\n")


for step in (name_and_icon, no_extensions, own_storage, older_xcode, signing_profiles, kept_messages,
             settings_screen, ghost, copying, restricted_channels, many_accounts, chat_tools, profile_id, without_premium):
    step()
    print("ok:", step.__name__)
