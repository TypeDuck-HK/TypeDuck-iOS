//
//  String+Extension.swift
//  CantoboardFramework
//
//  Created by Alex Man on 3/27/21.
//

import Foundation
import UIKit

extension String {
    func size(withFont font: UIFont) -> CGSize {
        return (self as NSString).size(withAttributes: Self.HKAttributed(withFont: font))
    }
    
    func caseChangeCount() -> Int {
        var caseChangeCount = 0
        var isLastCharUppercase: Bool? = nil
        for c in self {
            if isLastCharUppercase != nil && isLastCharUppercase != c.isUppercase {
                caseChangeCount += 1
            }
            isLastCharUppercase = c.isUppercase
        }
        return caseChangeCount
    }
    
    func caseMorph(caseForm: String) -> String {
        return Self.caseMorph(rimeText: self, englishText: caseForm)
    }
    
    func commonSuffix<T: StringProtocol>(with aString: T, options: String.CompareOptions = []) -> String {
        return String(zip(reversed(), aString.reversed())
            .lazy
            .prefix(while: { (lhs: Character, rhs: Character) in
                String(lhs).compare(String(rhs), options: options) == .orderedSame
            })
            .map { (lhs: Character, _: Character) in lhs }
            .reversed())
    }
    
    // Apply the case if english text to rime text. e.g. rime text: a b'c, english text: Abc. Return A b'c
    private static func caseMorph(rimeText: String, englishText: String) -> String {
        var casedMorphedText = ""
        
        var rimeTextCharIndex = rimeText.startIndex, englishTextCharIndex = englishText.startIndex
        while rimeTextCharIndex != rimeText.endIndex && englishTextCharIndex != englishText.endIndex {
            let rc = rimeText[rimeTextCharIndex], ec = englishText[englishTextCharIndex]
            if rc.isEnglishLetter {
                let isEnglishCharUppercased = ec.isUppercase
                if isEnglishCharUppercased {
                    casedMorphedText.append(rc.uppercased())
                } else {
                    casedMorphedText.append(rc.lowercased())
                }
            } else {
                casedMorphedText.append(rc)
            }
            rimeTextCharIndex = rimeText.index(after: rimeTextCharIndex)
            if rc != " " && rc != "'" {
                englishTextCharIndex = englishText.index(after: englishTextCharIndex)
            }
        }
        while rimeTextCharIndex != rimeText.endIndex {
            casedMorphedText.append(rimeText[rimeTextCharIndex])
            rimeTextCharIndex = rimeText.index(after: rimeTextCharIndex)
        }
        return casedMorphedText
    }
    
    var withoutTailingDigit: String {
        guard let last else { return "" }
        if last.isNumber && last.isASCII {
            return String(self.prefix(count - 1))
        } else {
            return self
        }
    }
    
    // Returns the start of the previous unit in a raw segmentational input text.
    // A 0 signifies the end of a nucleus, coda or final. Jumps to the start of it, signified by 7, 8 or 9 respectively.
    func segmentIndex(before currentIndex: Index) -> Index? {
        guard currentIndex > startIndex else { return nil }
        let prevIndex = index(before: currentIndex)
        return self[prevIndex] == "0" ? prefix(upTo: prevIndex).lastIndex(where: { "7"..."9" ~= $0 }) : prevIndex
    }
    
    // Returns the start of the next unit in a raw segmentational input text.
    // A 7, 8 or 9 signifies the start of a nucleus, coda or final respectively. Skips past the end of it, signified by 0.
    func segmentIndex(after currentIndex: Index) -> Index? {
        guard currentIndex < endIndex else { return nil }
        if "7"..."9" ~= self[currentIndex], let closeIndex = suffix(from: currentIndex).firstIndex(of: "0") {
            return index(after: closeIndex)
        }
        return index(after: currentIndex)
    }
    
    static func attributed(withLocale locale: String, withFont font: UIFont? = nil, withForegroundColor foregroundColor: UIColor? = nil, withParagraphStyle paragraphStyle: NSMutableParagraphStyle? = nil) -> [NSAttributedString.Key : Any] {
        var attributes: [NSAttributedString.Key : Any] = [:]
        attributes[NSAttributedString.Key(kCTLanguageAttributeName as String)] = locale
        
        if let font = font {
            attributes[.font] = font
        }
        
        if let foregroundColor = foregroundColor {
            attributes[.foregroundColor] = foregroundColor
        }
        
        if let paragraphStyle = paragraphStyle {
            attributes[.paragraphStyle] = paragraphStyle
        }
        
        return attributes
    }
    
    func toAttributedString(withLocale locale: String, withFont font: UIFont? = nil, withForegroundColor foregroundColor: UIColor? = nil, withParagraphStyle paragraphStyle: NSMutableParagraphStyle? = nil) -> NSAttributedString {
        NSAttributedString(string: self, attributes: Self.attributed(withLocale: locale, withFont: font, withForegroundColor: foregroundColor, withParagraphStyle: paragraphStyle))
    }
    
    // Render the string in HK Chinese style. (標點置中)
    static func HKAttributed(withFont font: UIFont? = nil, withForegroundColor foregroundColor: UIColor? = nil, withParagraphStyle paragraphStyle: NSMutableParagraphStyle? = nil) -> [NSAttributedString.Key : Any] {
        attributed(withLocale: "zh-HK", withFont: font, withForegroundColor: foregroundColor, withParagraphStyle: paragraphStyle)
    }
    
    func toHKAttributedString(withFont font: UIFont? = nil, withForegroundColor foregroundColor: UIColor? = nil, withParagraphStyle paragraphStyle: NSMutableParagraphStyle? = nil) -> NSAttributedString {
        toAttributedString(withLocale: "zh-HK", withFont: font, withForegroundColor: foregroundColor, withParagraphStyle: paragraphStyle)
    }
    
    var toHKAttributedString: NSAttributedString {
        toHKAttributedString()
    }
    
    func index(at: Int) -> Index? {
        guard 0 <= at && at <= count else { return nil }
        return index(startIndex, offsetBy: at)
    }
    
    func char(at: Int) -> Character? {
        guard 0 <= at && at < count else { return nil }
        return self[index(startIndex, offsetBy: at)]
    }
}

extension NSAttributedString {
    func withAttribute(_ attribute: Key, _ value: Any) -> NSMutableAttributedString {
        let mutableAttributedString = NSMutableAttributedString(attributedString: self)
        mutableAttributedString.addAttribute(attribute, value: value, range: NSMakeRange(0, length))
        return mutableAttributedString
    }
}
