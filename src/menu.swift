        if messages.count == 1, let sled = message.sledAttribute, !sled.versions.isEmpty || sled.deletedAt != 0 {
            let isRussian = chatPresentationInterfaceState.strings.baseLanguageCode == "ru"
            let formatter = DateFormatter()
            formatter.dateFormat = "dd.MM.yyyy HH:mm"
            let dateString: (Int32) -> String = { formatter.string(from: Date(timeIntervalSince1970: Double($0))) }
            let smallFont: ContextMenuActionItemFont = .custom(font: Font.regular(floor(chatPresentationInterfaceState.fontSize.baseDisplaySize * 0.8)), height: nil, verticalOffset: nil)

            if !actions.isEmpty {
                actions.append(.separator)
            }
            if !sled.versions.isEmpty {
                let backTitle = chatPresentationInterfaceState.strings.Common_Back
                actions.append(.action(ContextMenuActionItem(text: isRussian ? "История правок (\(sled.versions.count))" : "Edit history (\(sled.versions.count))", icon: { theme in
                    return generateTintedImage(image: UIImage(bundleImageName: "Chat/Context Menu/Edit"), color: theme.actionSheet.primaryTextColor)
                }, action: { c, _ in
                    var subItems: [ContextMenuItem] = []
                    subItems.append(.action(ContextMenuActionItem(text: backTitle, icon: { theme in
                        return generateTintedImage(image: UIImage(bundleImageName: "Chat/Context Menu/Back"), color: theme.actionSheet.primaryTextColor)
                    }, iconPosition: .left, action: { c, _ in
                        c?.popItems()
                    })))
                    subItems.append(.separator)
                    for version in sled.versions.reversed() {
                        let shownText = version.text.count > 1000 ? String(version.text.prefix(1000)) + "…" : version.text
                        subItems.append(.action(ContextMenuActionItem(text: "\(dateString(version.date))\n\(shownText)", textLayout: .multiline, textFont: smallFont, icon: { _ in
                            return nil
                        }, action: { c, _ in
                            c?.dismiss(completion: {
                                UIPasteboard.general.string = version.text
                            })
                        })))
                    }
                    c?.pushItems(items: .single(ContextController.Items(content: .list(subItems))))
                })))
            }
            if sled.deletedAt != 0 {
                let noAction: ((ContextMenuActionItem.Action) -> Void)? = nil
                actions.append(.action(ContextMenuActionItem(text: (isRussian ? "Удалено: " : "Deleted: ") + dateString(sled.deletedAt), textLayout: .multiline, textFont: smallFont, icon: { _ in
                    return nil
                }, action: noAction)))
            }
        }

