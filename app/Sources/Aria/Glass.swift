import SwiftUI

// MARK: - BASE-10: il vetro vero di Apple (Liquid Glass) nelle Impostazioni
//
// Da macOS 26 schede, distintivi e pulsanti principali sono di vetro (glassEffect / stile .glass); su macOS 13, 14 e 15 resta la grafica di prima
// (riquadri disegnati a mano). Un solo posto per decidere: le viste usano questi tre ritocchi, non le API del vetro direttamente.

extension View {
    /// Una scheda (le versioni di Aria, una riga di modello, una sezione): vetro con gli angoli tondi; scelta = vetro tinto col colore di sistema e bordo.
    @ViewBuilder
    func ariaCard(cornerRadius: CGFloat, selected: Bool = false, fill: Color = Color.primary.opacity(0.04),
                  stroke: Color = Color.primary.opacity(0.12), lineWidth: CGFloat = 1) -> some View {
        if #available(macOS 26.0, *) {
            // il vetro va DIETRO al contenuto, come vista a parte: messo sulla scheda stessa (self.glassEffect) su macOS 26 e 27 copre testo e
            // icone, e la scheda sembra vuota (visto dal vivo). Cosi' il contenuto resta disegnato normale, sopra il vetro.
            self.background { Color.clear.glassEffect(selected ? .regular.tint(Color.accentColor.opacity(0.22)) : .regular, in: .rect(cornerRadius: cornerRadius)) }
                .overlay(RoundedRectangle(cornerRadius: cornerRadius).strokeBorder(selected ? Color.accentColor : Color.clear, lineWidth: 2))
        } else {
            self.background(RoundedRectangle(cornerRadius: cornerRadius).fill(selected ? Color.accentColor.opacity(0.10) : fill))
                .overlay(RoundedRectangle(cornerRadius: cornerRadius).stroke(selected ? Color.accentColor : stroke, lineWidth: selected ? 2 : lineWidth))
        }
    }

    /// Il distintivo piccolo («In uso», «solo lettura»…): una capsula di vetro tinta.
    @ViewBuilder
    func ariaBadge(_ tint: Color = .accentColor) -> some View {
        if #available(macOS 26.0, *) {
            self.background { Color.clear.glassEffect(.regular.tint(tint.opacity(0.35)), in: .capsule) }      // dietro al testo, come per le schede
        } else {
            self.background(tint.opacity(0.2), in: Capsule())
        }
    }

    /// I pulsanti: di vetro da macOS 26 (`prominent` = quello principale, tinto); prima, lo stile che avevano.
    @ViewBuilder
    func ariaButton(prominent: Bool = false) -> some View {
        if #available(macOS 26.0, *) {
            if prominent { self.buttonStyle(.glassProminent) } else { self.buttonStyle(.glass) }
        } else {
            self
        }
    }
}
