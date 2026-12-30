import Foundation
import Postbox
import SwiftSignalKit

/// The switches of the "След Настройки" screen. Local to the device, the same for all accounts.
public enum SledSettings {
    public enum Key: String, CaseIterable {
        case keepDeletedPrivate
        case keepDeletedGroups
        case keepDeletedChannels
        case editHistory
        case ghost
        case hideReads
        case allowCopy
        case showRestricted
        case backgroundBanners
        case confirmSend
        case profileId
        case forwardWithoutAuthor
        case quickTranslate
        case translateChats
        case voiceToText

        var defaultValue: Bool {
            switch self {
            case .ghost, .hideReads, .allowCopy, .showRestricted, .confirmSend:
                return false
            default:
                return true
            }
        }
    }

    public enum VoiceEffect: Int, CaseIterable {
        case none = 0
        case high = 1
        case low = 2
        case robot = 3
        case echo = 4
    }

    public static func isOn(_ key: Key) -> Bool {
        return (UserDefaults.standard.object(forKey: "sled." + key.rawValue) as? Bool) ?? key.defaultValue
    }

    public static func set(_ key: Key, _ value: Bool) {
        UserDefaults.standard.set(value, forKey: "sled." + key.rawValue)
    }

    public static var voiceEffect: VoiceEffect {
        get {
            return VoiceEffect(rawValue: UserDefaults.standard.integer(forKey: "sled.voiceEffect")) ?? .none
        }
        set {
            UserDefaults.standard.set(newValue.rawValue, forKey: "sled.voiceEffect")
        }
    }

    /// Set by the "forward without author" menu item for the forward it starts; main thread only.
    public static var nextForwardHidesAuthor = false

    /// Set while a sticker the user has confirmed is being sent; main thread only.
    public static var stickerConfirmed = false

    public static func takeNextForwardHidesAuthor() -> Bool {
        let value = self.nextForwardHidesAuthor
        self.nextForwardHidesAuthor = false
        return value
    }
}

/// The messages kept after their deletion, so they can be cleared at once.
struct SledDeletedIndex: Codable {
    struct Item: Codable, Equatable {
        var peerId: Int64
        var id: Int32
    }

    static let limit = 20000

    var items: [Item]
}

private let sledDeletedIndexKey: ValueBoxKey = {
    let key = ValueBoxKey(length: 4)
    key.setInt32(0, value: 0x536C6564)
    return key
}()

func sledIndexDeleted(transaction: Transaction, ids: [MessageId]) {
    if ids.isEmpty {
        return
    }
    transaction.updatePreferencesEntry(key: sledDeletedIndexKey, { entry in
        var index = entry?.get(SledDeletedIndex.self) ?? SledDeletedIndex(items: [])
        index.items.append(contentsOf: ids.map { SledDeletedIndex.Item(peerId: $0.peerId.toInt64(), id: $0.id) })
        if index.items.count > SledDeletedIndex.limit {
            index.items.removeFirst(index.items.count - SledDeletedIndex.limit)
        }
        return PreferencesEntry(index)
    })
}

/// Really deletes every kept message of the account; returns how many there were.
public func sledClearDeletedMessages(account: Account) -> Signal<Int, NoError> {
    let mediaBox = account.postbox.mediaBox
    return account.postbox.transaction { transaction -> Int in
        let items = transaction.getPreferencesEntry(key: sledDeletedIndexKey)?.get(SledDeletedIndex.self)?.items ?? []
        var ids: [MessageId] = []
        for item in items {
            let id = MessageId(peerId: PeerId(item.peerId), namespace: Namespaces.Message.Cloud, id: item.id)
            if let attribute = transaction.getMessage(id)?.sledAttribute, attribute.deletedAt != 0 {
                ids.append(id)
            }
        }
        _internal_deleteMessages(transaction: transaction, mediaBox: mediaBox, ids: ids)
        transaction.updatePreferencesEntry(key: sledDeletedIndexKey, { _ in
            return PreferencesEntry(SledDeletedIndex(items: []))
        })
        return ids.count
    }
}

/// The peer of a request that may have to stay on this device.
func sledHidesReads(postbox: Postbox, peerId: PeerId) -> Signal<Bool, NoError> {
    return postbox.transaction { transaction -> Bool in
        return sledHidesReads(peer: transaction.getPeer(peerId))
    }
}

private func sledSelfDestructs(_ message: Message) -> Bool {
    return message.containsSecretMedia || message.attributes.contains(where: { $0 is AutoremoveTimeoutMessageAttribute || $0 is AutoclearTimeoutMessageAttribute })
}

/// Played and viewed marks to send: all, or with hidden reads only those of self-destructing messages.
func sledSentConsumedIds(transaction: Transaction, peerId: PeerId, ids: [MessageId]) -> [MessageId] {
    if !sledHidesReads(peer: transaction.getPeer(peerId)) {
        return ids
    }
    return ids.filter { id in
        return transaction.getMessage(id).flatMap(sledSelfDestructs) ?? true
    }
}

func sledAllowsCopy(_ message: Message) -> Bool {
    return SledSettings.isOn(.allowCopy) && !sledSelfDestructs(message)
}

/// The server refuses to forward from a protected chat, so such a message is sent as a new one.
func sledCopiesProtected(transaction: Transaction, message: Message) -> Bool {
    if !sledAllowsCopy(message) {
        return false
    }
    var isProtected = message.flags.contains(.CopyProtected)
    if let group = message.peers[message.id.peerId] as? TelegramGroup, group.flags.contains(.copyProtectionEnabled) {
        isProtected = true
    } else if let channel = message.peers[message.id.peerId] as? TelegramChannel, channel.flags.contains(.copyProtectionEnabled) {
        isProtected = true
    } else if let cachedData = transaction.getPeerCachedData(peerId: message.id.peerId) as? CachedUserData, cachedData.flags.contains(.copyProtectionEnabled) || cachedData.flags.contains(.myCopyProtectionEnabled) {
        isProtected = true
    }
    if !isProtected {
        return false
    }
    guard let media = message.media.first else {
        return !message.text.isEmpty
    }
    return media is TelegramMediaImage || media is TelegramMediaFile || media is TelegramMediaWebpage || media is TelegramMediaMap || media is TelegramMediaContact
}

/// Channels keep sending reads: nobody there sees who has read a post. So do secret chats, whose timers start at the read.
func sledHidesReads(peer: Peer?) -> Bool {
    if !SledSettings.isOn(.hideReads) || peer is TelegramSecretChat {
        return false
    }
    if let channel = peer as? TelegramChannel, case .broadcast = channel.info {
        return false
    }
    return true
}

private let sledRegistrationPoints: [(id: Int64, date: Int32)] = [
    (2_768_409, 1_383_264_000), (7_679_610, 1_388_448_000), (15_835_244, 1_392_940_000),
    (44_634_663, 1_399_334_000), (63_263_518, 1_414_454_000), (101_260_938, 1_425_600_000),
    (130_029_930, 1_441_324_000), (157_242_073, 1_446_768_000), (171_295_414, 1_457_481_000),
    (222_021_233, 1_465_344_000), (278_941_742, 1_473_465_000), (328_594_461, 1_482_969_000),
    (369_669_043, 1_490_918_000), (400_169_472, 1_501_459_000), (805_158_066, 1_563_208_000),
    (1_974_255_900, 1_634_000_000)
]

/// The year an account was probably made, from its id; nil where the ids tell nothing useful.
public func sledRegistrationYear(userId: Int64) -> String? {
    guard let first = sledRegistrationPoints.first, let last = sledRegistrationPoints.last else {
        return nil
    }
    if userId < first.id {
        return "2013"
    }
    if userId > last.id {
        return "2021+"
    }
    for i in 1 ..< sledRegistrationPoints.count {
        let (low, high) = (sledRegistrationPoints[i - 1], sledRegistrationPoints[i])
        if userId <= high.id {
            let part = Double(userId - low.id) / Double(high.id - low.id)
            let date = Date(timeIntervalSince1970: Double(low.date) + part * Double(high.date - low.date))
            return "\(Calendar(identifier: .gregorian).component(.year, from: date))"
        }
    }
    return nil
}
