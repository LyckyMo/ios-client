                if notify && SledSettings.isOn(.backgroundBanners) && UIApplication.shared.applicationState == .background {
                    let content = UNMutableNotificationContent()
                    let isRussian = strongSelf.context.sharedContext.currentPresentationData.with({ $0 }).strings.baseLanguageCode == "ru"
                    let chatTitle = firstMessage.peers[firstMessage.id.peerId].flatMap { EnginePeer($0).debugDisplayTitle } ?? ""
                    let peerId = firstMessage.id.peerId.toInt64()
                    let messageId = firstMessage.id.id
                    let accountId = strongSelf.context.account.id.int64
                    let text = firstMessage.text.isEmpty ? (isRussian ? "Вложение" : "Attachment") : String(firstMessage.text.prefix(300))
                    let author = firstMessage.author.flatMap { EnginePeer($0).debugDisplayTitle } ?? ""
                    let showsText = strongSelf.inAppNotificationSettings?.displayPreviews ?? true
                    let post: (Bool) -> Void = { locked in
                        if locked || !showsText {
                            content.title = isRussian ? "След" : "Sled"
                            content.body = isRussian ? "Новое сообщение" : "New message"
                        } else {
                            content.title = chatTitle
                            content.body = author.isEmpty || author == chatTitle ? text : "\(author): \(text)"
                        }
                        content.sound = .default
                        content.threadIdentifier = "\(peerId)"
                        content.userInfo = ["peerId": "\(peerId)", "accountId": "\(accountId)"]
                        UNUserNotificationCenter.current().add(UNNotificationRequest(identifier: "sled-\(accountId)-\(peerId)-\(messageId)", content: content, trigger: nil), withCompletionHandler: nil)
                    }
                    if firstMessage.id.peerId.namespace == Namespaces.Peer.SecretChat {
                        post(true)
                    } else if let appLockContext = strongSelf.context.sharedContext.appLockContext as? AppLockContextImpl {
                        let _ = (appLockContext.isCurrentlyLocked
                        |> take(1)
                        |> deliverOnMainQueue).startStandalone(next: { locked in
                            post(locked)
                        })
                    } else {
                        post(false)
                    }
                }
