//
//  OnsetNucleusCodaKeyboardView.swift
//  CantoboardFramework
//
//  Created by Alex Man on 29/12/26.
//

class OnsetNucleusCodaKeyboardView: SegmentationalKeyboardView {
    override var mainButtonLayout: [[[String?]]] {
        var layout = [
            [
                ["b", "p", "m", "f"],
                ["d", "t", "n", "l"],
                ["z", "c", "s", "j"],
                ["g", "k", "N", "h"],
                ["G", "K", "w", "X"],
            ],
            [
                ["aa", "a"],
                ["e", "i"],
                ["o", "u"],
                ["oe", "yu"],
                ["eo", "X"],
            ],
            [
                ["m", "n", "ng"],
                ["p", "t", "k"],
                ["i", "u", "X"],
                ["1", "2", "3"],
                ["4", "5", "6"],
            ],
        ]
        var rightSideButtons = ["⌫", "。", "，", "？", "！"]
        if layoutConstants.ref.idiom == .phone { rightSideButtons = rightSideButtons.reversed() }
        layout[2] = zip(layout[2], rightSideButtons).map { $0 + [$1] }
        return layout
    }
    
    override func buttonToKeyCap(side: Int, key: String) -> KeyCap {
        let keyCapType: SegmentationalKeyCapType
        let firstCharacter = key.first
        switch side {
        case 0: keyCapType = .initial
        case 1: keyCapType = .nucleus
        case 2 where firstCharacter?.isEnglishLetter == true: keyCapType = .coda
        case 2 where firstCharacter?.isDigit == true: keyCapType = .tone
        case 2 where firstCharacter == "⌫": return .backspace
        case 2: keyCapType = .punctuation
        default: fatalError("Unexpected side \(side). 0..<3 expected")
        }
        return .jyutPingSegmentational(.onsetNucleusCoda, keyCapType, key)
    }
    
    override func configureLowerRightSystemKeyCap(_ keyCaps: inout [[KeyCap]]) {
        super.configureLowerRightSystemKeyCap(&keyCaps)
        keyCaps[2] = keyCaps[2].filter { $0 != .backspace }
    }
}
