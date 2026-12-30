                if SledSettings.isOn(.forwardWithoutAuthor) {
                    actions.append(.action(ContextMenuActionItem(text: chatPresentationInterfaceState.strings.baseLanguageCode == "ru" ? "Переслать без автора" : "Forward without author", icon: { theme in
                        return generateTintedImage(image: UIImage(bundleImageName: "Chat/Context Menu/Forward"), color: theme.actionSheet.primaryTextColor)
                    }, action: { _, f in
                        SledSettings.nextForwardHidesAuthor = true
                        interfaceInteraction.forwardMessages(selectAll || isImage ? messages : [message])
                        f(.dismissWithoutContent)
                    })))
                }
