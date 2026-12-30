import Foundation
import UIKit
import Display
import SwiftSignalKit
import TelegramCore
import TelegramPresentationData
import ItemListUI
import PresentationDataUtils
import AccountContext

private final class SledSettingsArguments {
    let toggle: (SledSettings.Key, Bool) -> Void
    let selectVoice: (SledSettings.VoiceEffect) -> Void
    let clearDeleted: () -> Void

    init(toggle: @escaping (SledSettings.Key, Bool) -> Void, selectVoice: @escaping (SledSettings.VoiceEffect) -> Void, clearDeleted: @escaping () -> Void) {
        self.toggle = toggle
        self.selectVoice = selectVoice
        self.clearDeleted = clearDeleted
    }
}

private enum SledSettingsEntry: ItemListNodeEntry {
    case header(id: Int32, section: Int32, text: String)
    case toggle(id: Int32, section: Int32, key: SledSettings.Key, title: String, value: Bool)
    case voice(id: Int32, section: Int32, effect: SledSettings.VoiceEffect, title: String, selected: Bool)
    case clear(id: Int32, section: Int32, title: String)
    case footer(id: Int32, section: Int32, text: String)

    var section: ItemListSectionId {
        switch self {
        case let .header(_, section, _), let .toggle(_, section, _, _, _), let .voice(_, section, _, _, _), let .clear(_, section, _), let .footer(_, section, _):
            return section
        }
    }

    var stableId: Int32 {
        switch self {
        case let .header(id, _, _), let .toggle(id, _, _, _, _), let .voice(id, _, _, _, _), let .clear(id, _, _), let .footer(id, _, _):
            return id
        }
    }

    static func <(lhs: SledSettingsEntry, rhs: SledSettingsEntry) -> Bool {
        return lhs.stableId < rhs.stableId
    }

    func item(presentationData: ItemListPresentationData, arguments: Any) -> ListViewItem {
        let arguments = arguments as! SledSettingsArguments
        switch self {
        case let .header(_, _, text):
            return ItemListSectionHeaderItem(presentationData: presentationData, text: text, sectionId: self.section)
        case let .toggle(_, _, key, title, value):
            return ItemListSwitchItem(presentationData: presentationData, systemStyle: .glass, title: title, value: value, sectionId: self.section, style: .blocks, updated: { value in
                arguments.toggle(key, value)
            })
        case let .voice(_, _, effect, title, selected):
            return ItemListCheckboxItem(presentationData: presentationData, systemStyle: .glass, title: title, style: .left, checked: selected, zeroSeparatorInsets: false, sectionId: self.section, action: {
                arguments.selectVoice(effect)
            })
        case let .clear(_, _, title):
            return ItemListActionItem(presentationData: presentationData, systemStyle: .glass, title: title, kind: .destructive, alignment: .natural, sectionId: self.section, style: .blocks, action: {
                arguments.clearDeleted()
            })
        case let .footer(_, _, text):
            return ItemListTextItem(presentationData: presentationData, text: .plain(text), sectionId: self.section)
        }
    }
}

private func sledSettingsEntries(isRussian: Bool) -> [SledSettingsEntry] {
    var entries: [SledSettingsEntry] = []
    var section: Int32 = -1
    let text: (String, String) -> String = { isRussian ? $0 : $1 }
    let nextId: () -> Int32 = { Int32(entries.count) }
    let header: (String) -> Void = { title in
        section += 1
        entries.append(.header(id: nextId(), section: section, text: title.uppercased()))
    }
    let toggle: (SledSettings.Key, String) -> Void = { key, title in
        entries.append(.toggle(id: nextId(), section: section, key: key, title: title, value: SledSettings.isOn(key)))
    }
    let footer: (String) -> Void = { value in
        entries.append(.footer(id: nextId(), section: section, text: value))
    }

    header(text("Удалённые сообщения", "Deleted messages"))
    toggle(.keepDeletedPrivate, text("Личные чаты", "Private chats"))
    toggle(.keepDeletedGroups, text("Группы", "Groups"))
    toggle(.keepDeletedChannels, text("Каналы", "Channels"))
    entries.append(.clear(id: nextId(), section: section, title: text("Очистить сохранённые", "Clear saved")))
    footer(text("Чужие удалённые сообщения остаются в чате с пометкой «удалено». Самоуничтожающиеся исчезают как обычно.", "Messages deleted by others stay in the chat, marked \"deleted\". Self-destructing ones disappear as usual."))

    header(text("Правки", "Edits"))
    toggle(.editHistory, text("История правок", "Edit history"))
    footer(text("Прежние тексты: удерживай сообщение и выбери «История правок».", "Hold a message and choose \"Edit history\"."))

    header(text("Невидимка", "Ghost"))
    toggle(.ghost, text("Не показывать «в сети» и «печатает»", "Hide online and typing"))
    toggle(.hideReads, text("Не отправлять прочтения", "Do not send read marks"))
    footer(text("Отправка сообщения может ненадолго показать тебя в сети. На других устройствах чаты останутся непрочитанными. Просмотр историй и чтение в секретных чатах видны как обычно.", "Sending a message may briefly show you online. Chats stay unread on your other devices. Story views and reads in secret chats are still visible."))

    header(text("Чаты", "Chats"))
    toggle(.allowCopy, text("Копировать и сохранять, где запрещено", "Copy and save where restricted"))
    toggle(.showRestricted, text("Показывать запрещённые каналы", "Show restricted channels"))
    toggle(.confirmSend, text("Проверять перед отправкой", "Check before sending"))
    toggle(.forwardWithoutAuthor, text("Кнопка «Переслать без автора»", "\"Forward without author\" button"))
    toggle(.quickTranslate, text("Перевод первым в меню сообщения", "Translate first in message menu"))
    toggle(.profileId, text("ID и год регистрации в профиле", "ID and registration year in profile"))
    footer(text("Проверка: голосовое и кружок сначала можно прослушать, перед стикером появится вопрос. Чат с запретом нужно открыть заново после включения. Каналы, которые Telegram удалил совсем, не откроются.", "Voice and video messages open for review first, stickers ask. Reopen a restricted chat after switching. Channels Telegram has removed entirely will not open."))

    header(text("Без премиума", "Without Premium"))
    toggle(.voiceToText, text("Голосовые и кружки в текст", "Voice and video messages to text"))
    toggle(.translateChats, text("Перевод всего чата", "Translate entire chats"))
    footer(text("Всё считает сам iPhone. При первом запуске он скачает языковые файлы. Перевод чата работает с iOS 18, полоса с кнопкой появится вверху чата на другом языке. После переключения открой чат заново.", "Runs on the iPhone itself, which downloads language files the first time. Chat translation needs iOS 18; its bar appears at the top of a chat in another language. Reopen the chat after switching."))

    header(text("Уведомления", "Notifications"))
    toggle(.backgroundBanners, text("Баннеры, пока приложение в фоне", "Banners while in background"))
    footer(text("Работает недолго после сворачивания, пока iOS не усыпит приложение.", "Works for a short time after leaving the app, until iOS suspends it."))

    header(text("Голос в голосовых", "Voice effect"))
    let titles: [(SledSettings.VoiceEffect, String)] = [
        (.none, text("Обычный", "Normal")), (.high, text("Высокий", "High")), (.low, text("Низкий", "Low")),
        (.robot, text("Робот", "Robot")), (.echo, text("Эхо", "Echo"))
    ]
    for (effect, title) in titles {
        entries.append(.voice(id: nextId(), section: section, effect: effect, title: title, selected: SledSettings.voiceEffect == effect))
    }
    return entries
}

public func sledSettingsController(context: AccountContext) -> ViewController {
    let revision = ValuePromise<Int>(0, ignoreRepeated: false)
    var presentImpl: ((ViewController) -> Void)?

    let arguments = SledSettingsArguments(toggle: { key, value in
        SledSettings.set(key, value)
        revision.set(0)
    }, selectVoice: { effect in
        SledSettings.voiceEffect = effect
        revision.set(0)
    }, clearDeleted: {
        let strings = context.sharedContext.currentPresentationData.with { $0 }.strings
        let isRussian = strings.baseLanguageCode == "ru"
        presentImpl?(textAlertController(context: context, title: nil, text: isRussian ? "Удалить с этого устройства все сохранённые удалённые сообщения этого аккаунта?" : "Remove all saved deleted messages of this account from this device?", actions: [
            TextAlertAction(type: .genericAction, title: strings.Common_Cancel, action: {}),
            TextAlertAction(type: .destructiveAction, title: strings.Common_Delete, action: {
                let _ = (sledClearDeletedMessages(account: context.account)
                |> deliverOnMainQueue).startStandalone(next: { count in
                    presentImpl?(textAlertController(context: context, title: nil, text: isRussian ? "Удалено: \(count)" : "Removed: \(count)", actions: [TextAlertAction(type: .defaultAction, title: strings.Common_OK, action: {})]))
                })
            })
        ]))
    })

    let signal = combineLatest(queue: .mainQueue(), context.sharedContext.presentationData, revision.get())
    |> map { presentationData, _ -> (ItemListControllerState, (ItemListNodeState, Any)) in
        let isRussian = presentationData.strings.baseLanguageCode == "ru"
        let controllerState = ItemListControllerState(presentationData: ItemListPresentationData(presentationData), title: .text(isRussian ? "След Настройки" : "Sled Settings"), leftNavigationButton: nil, rightNavigationButton: nil, backNavigationButton: ItemListBackButton(title: presentationData.strings.Common_Back))
        let listState = ItemListNodeState(presentationData: ItemListPresentationData(presentationData), entries: sledSettingsEntries(isRussian: isRussian), style: .blocks, animateChanges: false)
        return (controllerState, (listState, arguments))
    }

    let controller = ItemListController(context: context, state: signal)
    presentImpl = { [weak controller] c in
        controller?.present(c, in: .window(.root))
    }
    return controller
}
