import Foundation
import Postbox

/// Local only, never sent: the earlier texts of an edited message and the time a message was deleted by its sender.
public final class SledMessageAttribute: MessageAttribute {
    public struct Version: Equatable {
        public let text: String
        public let date: Int32

        public init(text: String, date: Int32) {
            self.text = text
            self.date = date
        }
    }

    static let maxVersions = 20

    /// Oldest first; the current text is the message's own.
    public let versions: [Version]
    /// 0 while the message still exists on the server.
    public let deletedAt: Int32

    public init(versions: [Version], deletedAt: Int32) {
        self.versions = versions
        self.deletedAt = deletedAt
    }

    required public init(decoder: PostboxDecoder) {
        let texts = decoder.decodeStringArrayForKey("t")
        let dates = decoder.decodeInt32ArrayForKey("d")
        self.versions = zip(texts, dates).map { Version(text: $0.0, date: $0.1) }
        self.deletedAt = decoder.decodeInt32ForKey("x", orElse: 0)
    }

    public func encode(_ encoder: PostboxEncoder) {
        encoder.encodeStringArray(self.versions.map { $0.text }, forKey: "t")
        encoder.encodeInt32Array(self.versions.map { $0.date }, forKey: "d")
        encoder.encodeInt32(self.deletedAt, forKey: "x")
    }
}

public extension Message {
    var sledAttribute: SledMessageAttribute? {
        for attribute in self.attributes {
            if let attribute = attribute as? SledMessageAttribute {
                return attribute
            }
        }
        return nil
    }
}

/// Postbox calls this for every write over a stored message, so a server copy cannot drop what we keep.
func sledCarryOver(previous: Message, updated: StoreMessage) -> StoreMessage {
    guard case let .Id(id) = updated.id, id.namespace == Namespaces.Message.Cloud, previous.id == id, id.peerId.namespace != Namespaces.Peer.SecretChat else {
        return updated
    }
    let own = updated.attributes.first(where: { $0 is SledMessageAttribute }) as? SledMessageAttribute
    let kept = own ?? previous.sledAttribute
    var versions = kept?.versions ?? []
    var changed = own == nil && kept != nil

    let isEdit = updated.attributes.contains(where: { $0 is EditedMessageAttribute })
    if SledSettings.isOn(.editHistory) && isEdit && previous.text != updated.text && !previous.text.isEmpty && previous.minAutoremoveOrClearTimeout == nil {
        var date = previous.timestamp
        for attribute in previous.attributes {
            if let attribute = attribute as? EditedMessageAttribute, attribute.date != 0 {
                date = attribute.date
            }
        }
        versions.append(SledMessageAttribute.Version(text: previous.text, date: date))
        if versions.count > SledMessageAttribute.maxVersions {
            versions.removeFirst(versions.count - SledMessageAttribute.maxVersions)
        }
        changed = true
    }
    if !changed {
        return updated
    }
    var attributes = updated.attributes.filter { !($0 is SledMessageAttribute) }
    attributes.append(SledMessageAttribute(versions: versions, deletedAt: kept?.deletedAt ?? 0))
    return updated.withUpdatedAttributes(attributes)
}

private func sledKeepsDeleted(_ message: Message) -> Bool {
    let key: SledSettings.Key
    if message.id.peerId.namespace == Namespaces.Peer.CloudUser {
        key = .keepDeletedPrivate
    } else if let channel = message.peers[message.id.peerId] as? TelegramChannel, case .broadcast = channel.info {
        key = .keepDeletedChannels
    } else {
        key = .keepDeletedGroups
    }
    // One already kept stays until it is cleared, whatever the switch says now.
    if !SledSettings.isOn(key) && (message.sledAttribute?.deletedAt ?? 0) == 0 {
        return false
    }
    if message.id.namespace != Namespaces.Message.Cloud || message.id.peerId.namespace == Namespaces.Peer.SecretChat {
        return false
    }
    // Self-destructing and auto-deleted messages go away as their sender asked.
    if !message.flags.contains(.Incoming) || message.minAutoremoveOrClearTimeout != nil || message.isEphemeral {
        return false
    }
    return !message.media.contains(where: { $0 is TelegramMediaAction })
}

/// For deletions that came from the server: marks the messages we keep and returns the ids that must really go.
func sledMarkDeleted(transaction: Transaction, ids: [MessageId]) -> [MessageId] {
    var result: [MessageId] = []
    var kept: [MessageId] = []
    for id in ids {
        guard let message = transaction.getMessage(id), sledKeepsDeleted(message) else {
            result.append(id)
            continue
        }
        let previous = message.sledAttribute
        var pts: Int32?
        if id.peerId.namespace == Namespaces.Peer.CloudChannel {
            pts = (transaction.getPeerChatState(id.peerId) as? ChannelState)?.pts
        }
        let storedPts = (message.attributes.first(where: { $0 is ChannelMessageStateVersionAttribute }) as? ChannelMessageStateVersionAttribute)?.pts
        if let previous = previous, previous.deletedAt != 0, pts == nil || pts == storedPts {
            continue
        }
        let deletedAt: Int32
        if let previous = previous, previous.deletedAt != 0 {
            deletedAt = previous.deletedAt
        } else {
            deletedAt = Int32(Date().timeIntervalSince1970)
            kept.append(id)
        }
        transaction.updateMessage(id, update: { current in
            var forwardInfo: StoreMessageForwardInfo?
            if let info = current.forwardInfo {
                forwardInfo = StoreMessageForwardInfo(authorId: info.author?.id, sourceId: info.source?.id, sourceMessageId: info.sourceMessageId, date: info.date, authorSignature: info.authorSignature, psaType: info.psaType, flags: info.flags)
            }
            var attributes = current.attributes.filter { !($0 is SledMessageAttribute) }
            if let pts = pts {
                // Stamped as current, so the chat does not ask the server about it again on every opening.
                attributes.removeAll(where: { $0 is ChannelMessageStateVersionAttribute })
                attributes.append(ChannelMessageStateVersionAttribute(pts: pts))
            }
            attributes.append(SledMessageAttribute(versions: previous?.versions ?? [], deletedAt: deletedAt))
            return .update(StoreMessage(id: current.id, customStableId: nil, globallyUniqueId: current.globallyUniqueId, groupingKey: current.groupingKey, threadId: current.threadId, timestamp: current.timestamp, flags: StoreMessageFlags(current.flags), tags: current.tags, globalTags: current.globalTags, localTags: current.localTags, forwardInfo: forwardInfo, authorId: current.author?.id, text: current.text, attributes: attributes, media: current.media))
        })
    }
    sledIndexDeleted(transaction: transaction, ids: kept)
    return result
}
