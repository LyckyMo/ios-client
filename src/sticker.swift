            if SledSettings.isOn(.confirmSend) && !SledSettings.stickerConfirmed {
                let isRussian = strongSelf.presentationData.strings.baseLanguageCode == "ru"
                strongSelf.present(textAlertController(context: strongSelf.context, title: nil, text: isRussian ? "Отправить стикер?" : "Send the sticker?", actions: [
                    TextAlertAction(type: .genericAction, title: strongSelf.presentationData.strings.Common_Cancel, action: {}),
                    TextAlertAction(type: .defaultAction, title: isRussian ? "Отправить" : "Send", action: { [weak self] in
                        SledSettings.stickerConfirmed = true
                        let _ = self?.controllerInteraction?.sendSticker(fileReference, silentPosting, schedule, query, clearInput, nil, nil, nil, bubbleUpEmojiOrStickersets)
                        SledSettings.stickerConfirmed = false
                    })
                ]), in: .window(.root))
                return false
            }
