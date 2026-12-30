import Foundation
import TelegramCore

/// Changes recorded voice in place: 16-bit mono samples at 48 kHz, in the order they are recorded.
final class SledVoiceEffect {
    private let effect: SledSettings.VoiceEffect
    private var ring: [Float]
    private var position = 0
    private var phase: Float = 0.0
    private var oscillator: Double = 0.0

    private static let window: Float = 2400.0
    private static let echoDelay = 12000

    init?(effect: SledSettings.VoiceEffect) {
        if effect == .none {
            return nil
        }
        self.effect = effect
        self.ring = [Float](repeating: 0.0, count: 16384)
    }

    private func delayed(_ delay: Float) -> Float {
        let whole = Int(delay)
        let part = delay - Float(whole)
        let mask = self.ring.count - 1
        let a = self.ring[(self.position - whole + self.ring.count) & mask]
        let b = self.ring[(self.position - whole - 1 + self.ring.count) & mask]
        return a + (b - a) * part
    }

    /// Two read heads half a window apart, each faded out where it jumps.
    private func shifted(ratio: Float) -> Float {
        let window = SledVoiceEffect.window
        self.phase += (1.0 - ratio) / window
        self.phase -= self.phase.rounded(.down)
        var second = self.phase + 0.5
        if second >= 1.0 {
            second -= 1.0
        }
        let firstGain = 1.0 - abs(2.0 * self.phase - 1.0)
        return self.delayed(self.phase * window) * firstGain + self.delayed(second * window) * (1.0 - firstGain)
    }

    func process(_ samples: UnsafeMutablePointer<Int16>, count: Int) {
        let mask = self.ring.count - 1
        for i in 0 ..< count {
            let input = Float(samples[i])
            self.position = (self.position + 1) & mask
            self.ring[self.position] = input
            let output: Float
            switch self.effect {
            case .none:
                output = input
            case .high:
                output = self.shifted(ratio: 1.45)
            case .low:
                output = self.shifted(ratio: 0.72)
            case .robot:
                self.oscillator += 2.0 * Double.pi * 70.0 / 48000.0
                if self.oscillator > 2.0 * Double.pi {
                    self.oscillator -= 2.0 * Double.pi
                }
                output = self.shifted(ratio: 0.9) * (0.35 + 0.9 * Float(sin(self.oscillator)))
            case .echo:
                output = input * 0.8 + self.delayed(Float(SledVoiceEffect.echoDelay)) * 0.45
                self.ring[self.position] = output
            }
            samples[i] = Int16(max(-32767.0, min(32767.0, output)))
        }
    }
}
