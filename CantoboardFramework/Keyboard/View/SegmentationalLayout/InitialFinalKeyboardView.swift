//
//  InitialFinalKeyboardView.swift
//  CantoboardFramework
//
//  Created by Alex Man on 29/12/26.
//

class InitialFinalKeyboardView: SegmentationalKeyboardView {
    override var mainButtonLayout: [[[String?]]] {
        [
            [
                ["b", "p", "m", "f"],
                ["d", "t", "n", "l"],
                ["z", "c", "s", "j"],
                ["g", "k", "N", "h"],
                ["G", "K", "w", "X"],
                ["。", "，", "？", "！"],
            ],
            [
                ["aa", "aai", "aau", "aam", "aan", "aang", "aap", "aat", "aak", "m"],
                [nil, "ai", "au", "am", "an", "ang", "ap", "at", "ak", "ng"],
                ["e", "ei", "eu", "em", nil, "eng", "ep", nil, "ek", "1"],
                ["i", nil, "iu", "im", "in", "ing", "ip", "it", "ik", "2"],
                ["o", "oi", "ou", nil, "on", "ong", nil, "ot", "ok", "3"],
                ["u", "ui", nil, nil, "un", "ung", nil, "ut", "uk", "4"],
                ["oe", "eoi", nil, nil, "eon", "oeng", nil, "eot", "oek", "5"],
                ["yu", nil, nil, nil, "yun", nil, nil, "yut", nil, "6"],
            ],
        ]
    }
    
    override func buttonToKeyCap(side: Int, key: String) -> KeyCap {
        let keyCapType: SegmentationalKeyCapType
        let firstCharacter = key.first
        switch side {
        case 0 where firstCharacter?.isEnglishLetter == true: keyCapType = .initial
        case 0: keyCapType = .punctuation
        case 1 where firstCharacter?.isDigit == true: keyCapType = .tone
        case 1: keyCapType = .final
        default: fatalError("Unexpected side \(side). 0..<2 expected")
        }
        return .jyutPingSegmentational(.initialFinal, keyCapType, key)
    }
}
