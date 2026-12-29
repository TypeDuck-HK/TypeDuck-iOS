//
//  OnsetNucleusCodaKeyboardView.swift
//  CantoboardFramework
//
//  Created by Alex Man on 29/12/26.
//

class OnsetNucleusCodaKeyboardView: SegmentationalKeyboardView {
    override var mainButtonLayout: [[[String?]]] {
        [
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
    }
    
    override func buttonToKeyCap(side: Int, key: String) -> KeyCap {
        let keyCapType: SegmentationalKeyCapType
        let firstCharacter = key.first
        switch side {
        case 0: keyCapType = .initial
        case 1: keyCapType = .nucleus
        case 2 where firstCharacter?.isDigit == true: keyCapType = .tone
        case 2: keyCapType = .coda
        default: fatalError("Unexpected side \(side). 0..<3 expected")
        }
        return .jyutPingSegmentational(keyCapType, key)
    }
}
