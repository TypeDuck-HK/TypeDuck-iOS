//
//  Settings.swift
//  Cantoboard
//
//  Created by Alex Man on 16/10/21.
//

import UIKit
import CantoboardFramework

struct Section {
    var header: String?
    var options: [Option]
    var footer: String?
    
    fileprivate init(_ header: String? = nil, _ options: [Option] = [], _ footer: String? = nil) {
        self.header = header
        self.options = options
        self.footer = footer
    }
}

protocol Option {
    var title: String { get }
    var description: String? { get }
    var videoUrl: String? { get }
    func dequeueCell(with controller: MainViewController) -> UITableViewCell
    func cellDidSelect()
    func updateSettings()
}

private class Switch: Option {
    var title: String
    var description: String?
    var videoUrl: String?
    var key: WritableKeyPath<Settings, Bool>
    var value: Bool
    
    private weak var controller: MainViewController?
    private var control: UISwitch!
    
    init(_ title: String, _ key: WritableKeyPath<Settings, Bool>, _ description: String? = nil, _ videoUrl: String? = nil) {
        self.title = title
        self.key = key
        self.value = Settings.cached[keyPath: key]
        self.description = description
        self.videoUrl = videoUrl
    }
    
    func dequeueCell(with controller: MainViewController) -> UITableViewCell {
        self.controller = controller
        control = UISwitch()
        control.isOn = value
        control.addTarget(self, action: #selector(updateSettings), for: .valueChanged)
        return OptionTableViewCell(option: self, optionView: control)
    }
    
    func cellDidSelect() {}
    
    @objc func updateSettings() {
        UIImpactFeedbackGenerator(style: .light).impactOccurred()
        value = control.isOn
        guard let controller = controller else { return }
        controller.settings[keyPath: key] = value
        controller.view.endEditing(true)
        Settings.save(controller.settings)
        controller.rebuildCells()
    }
}

private class Segment<T: Equatable>: Option {
    var title: String
    var description: String?
    var videoUrl: String?
    var key: WritableKeyPath<Settings, T>
    var value: T
    var options: KeyValuePairs<String, T>
    
    private weak var controller: MainViewController?
    private var control: UISegmentedControl!
    
    init(_ title: String, _ key: WritableKeyPath<Settings, T>, _ options: KeyValuePairs<String, T>, _ description: String? = nil, _ videoUrl: String? = nil) {
        self.title = title
        self.key = key
        self.value = Settings.cached[keyPath: key]
        self.options = options
        self.description = description
        self.videoUrl = videoUrl
    }
    
    func dequeueCell(with controller: MainViewController) -> UITableViewCell {
        self.controller = controller
        control = UISegmentedControl(items: options.map { $0.key })
        control.setTitleTextAttributes(String.HKAttribute, for: .normal)
        control.selectedSegmentIndex = options.firstIndex(where: { $1 == value }) ?? 0
        control.apportionsSegmentWidthsByContent = key != \.interfaceLanguage && Settings.cached.interfaceLanguage == .english
        control.addTarget(self, action: #selector(updateSettings), for: .valueChanged)
        return OptionTableViewCell(option: self, optionView: control)
    }
    
    func cellDidSelect() {}
    
    @objc func updateSettings() {
        UIImpactFeedbackGenerator(style: .light).impactOccurred()
        value = options[control.selectedSegmentIndex].value
        guard let controller = controller else { return }
        controller.settings[keyPath: key] = value
        controller.view.endEditing(true)
        Settings.save(controller.settings)
        controller.rebuildCells()
    }
}

private class IntStepper<T: BinaryInteger>: Option {
    var title: String
    var description: String?
    var videoUrl: String?
    var key: WritableKeyPath<Settings, T>
    var minimumValue, value, maximumValue, stepValue: T
    
    private weak var controller: MainViewController?
    private var control: UIStepper!
    private var valueLabel: UILabel!
    
    init(_ title: String, _ key: WritableKeyPath<Settings, T>, minimumValue: T, maximumValue: T, stepValue: T, _ description: String? = nil, _ videoUrl: String? = nil) {
        self.title = title
        self.key = key
        self.minimumValue = minimumValue
        self.value = Settings.cached[keyPath: key]
        self.maximumValue = maximumValue
        self.stepValue = stepValue
        self.description = description
        self.videoUrl = videoUrl
    }
    
    func dequeueCell(with controller: MainViewController) -> UITableViewCell {
        self.controller = controller
        control = UIStepper()
        control.minimumValue = Double(minimumValue)
        control.value = Double(value)
        control.maximumValue = Double(maximumValue)
        control.stepValue = Double(stepValue)
        control.addTarget(self, action: #selector(updateSettings), for: .valueChanged)
        
        valueLabel = UILabel()
        valueLabel.attributedText = String(value).toHKAttributedString
        
        return OptionTableViewCell(option: self, optionViews: [valueLabel, control])
    }
    
    func cellDidSelect() {}
    
    @objc func updateSettings() {
        UIImpactFeedbackGenerator(style: .light).impactOccurred()
        valueLabel.attributedText = String(T(control.value)).toHKAttributedString
        value = T(control.value)
        guard let controller = controller else { return }
        controller.settings[keyPath: key] = value
        controller.view.endEditing(true)
        Settings.save(controller.settings)
    }
}

private class ColorPicker<T: UIColor>: Option {
    var title: String
    var description: String?
    var videoUrl: String?
    var key: WritableKeyPath<Settings, T>
    var value: T
    
    private weak var controller: MainViewController?
    var colorPreview: UIView!
    var colorPickerDelegate: ColorPickerDelegate<T>?
    
    init(_ title: String, _ key: WritableKeyPath<Settings, T>, _ description: String? = nil, _ videoUrl: String? = nil) {
        self.title = title
        self.key = key
        self.value = Settings.cached[keyPath: key]
        self.description = description
        self.videoUrl = videoUrl
    }
    
    func dequeueCell(with controller: MainViewController) -> UITableViewCell {
        self.controller = controller
        colorPreview = RoundedUIView()
        colorPreview.backgroundColor = value
        let cell = OptionTableViewCell(option: self, optionView: colorPreview)
        cell.selectionStyle = .default
        NSLayoutConstraint.activate([
            colorPreview.widthAnchor.constraint(greaterThanOrEqualToConstant: 24),
            colorPreview.widthAnchor.constraint(equalTo: colorPreview.heightAnchor),
            colorPreview.topAnchor.constraint(equalTo: cell.contentView.topAnchor, constant: 8),
        ])
        return cell
    }
    
    func cellDidSelect() {
        if #available(iOS 14.0, *) {
            let colorPickerDelegate = colorPickerDelegate ?? ColorPickerDelegate(colorPicker: self)
            self.colorPickerDelegate = colorPickerDelegate
            let colorPicker = UIColorPickerViewController()
            colorPicker.title = title
            colorPicker.selectedColor = value
            colorPicker.supportsAlpha = false
            colorPicker.delegate = colorPickerDelegate
            colorPicker.modalPresentationStyle = .popover
            colorPicker.popoverPresentationController?.sourceView = colorPreview
            guard let controller = controller else { return }
            controller.present(colorPicker, animated: true)
        } else {
            // Never mind
        }
    }
    
    func updateSettings() {
        colorPreview.backgroundColor = value
        guard let controller = controller else { return }
        controller.settings[keyPath: key] = value
        controller.view.endEditing(true)
        Settings.save(controller.settings)
    }
}

private class RoundedUIView: UIView {
    override public func layoutSubviews() {
        super.layoutSubviews()
        layer.cornerRadius = frame.width / 2
        layer.masksToBounds = true
        layer.borderColor = UIColor.separator.cgColor
        layer.borderWidth = 1
    }
    
    override func traitCollectionDidChange(_ previousTraitCollection: UITraitCollection?) {
        super.traitCollectionDidChange(previousTraitCollection)
        layer.borderColor = UIColor.separator.cgColor
    }
}

private class ColorPickerDelegate<T: UIColor>: NSObject, UIColorPickerViewControllerDelegate {
    let colorPicker: ColorPicker<T>!
    
    init(colorPicker: ColorPicker<T>) {
        self.colorPicker = colorPicker
    }
    
    @available(iOS 14.0, *)
    func colorPickerViewController(_ viewController: UIColorPickerViewController, didSelect color: UIColor, continuously: Bool) {
        guard let color = color as? T else { return }
        colorPicker.value = color
        colorPicker.updateSettings()
    }
}

extension Settings {
    static var interfaceLanguageOption: Option {
        Segment(LocalizedStrings.interfaceLanguage, \.interfaceLanguage, [
            LocalizedStrings.interfaceLanguage_chinese: .chinese,
            LocalizedStrings.interfaceLanguage_english: .english,
        ])
    }
    
    static func buildSections() -> [Section] {
        let isPad = UIDevice.current.userInterfaceIdiom == .pad
        let isQwerty = Settings.cached.cantoneseKeyboardLayout == .qwerty
        let inputMethodOptions: [Option?] = [
            isQwerty ? Switch(LocalizedStrings.mixedMode, \.isMixedModeEnabled) : nil,
            isPad ? nil : Switch(LocalizedStrings.longPressSymbolKeys, \.isLongPressSymbolKeysEnabled, LocalizedStrings.longPressSymbolKeys_description, "long_press_symbols"),
            Switch(LocalizedStrings.smartFullStop, \.isSmartFullStopEnabled,
                   LocalizedStrings.smartFullStop_description, "smart_full_stop"),
            Switch(LocalizedStrings.audioFeedback, \.isAudioFeedbackEnabled),
            isPad ? nil : Switch(LocalizedStrings.tapHapticFeedback, \.isTapHapticFeedbackEnabled),
            isPad ? nil : Switch(LocalizedStrings.enableCharPreview, \.enableCharPreview),
            Switch(LocalizedStrings.showEmojiKey, \.showEmojiKey,
                   isPad ? nil : LocalizedStrings.showEmojiKey_description),
            Switch(LocalizedStrings.enableSystemLexicon, \.enableSystemLexicon),
            Segment(LocalizedStrings.candidateFontSize, \.candidateFontSize, [
                    LocalizedStrings.candidateFontSize_small: .small,
                    LocalizedStrings.candidateFontSize_normal: .normal,
                    LocalizedStrings.candidateFontSize_large: .large,
            ]),
            Segment(LocalizedStrings.candidateGap, \.candidateGap, [
                    LocalizedStrings.candidateGap_normal: .normal,
                    LocalizedStrings.candidateGap_large: .large,
            ]),
            Segment(LocalizedStrings.candidateSelectMode, \.candidateSelectMode, [
                    LocalizedStrings.candidateSelectMode_expandDownward: .expandDownward,
                    LocalizedStrings.candidateSelectMode_scrollRight: .scrollRight,
            ]),
            Segment(LocalizedStrings.symbolShape, \.symbolShape, [
                    LocalizedStrings.symbolShape_half: .half,
                    LocalizedStrings.symbolShape_full: .full,
                    LocalizedStrings.symbolShape_smart: .smart,
            ]),
        ]
        let padSection = Section(
            LocalizedStrings.padSettings,
            [
                Segment(LocalizedStrings.candidateBarStyle, \.fullPadCandidateBar, [
                        LocalizedStrings.candidateBarStyle_full: true,
                        LocalizedStrings.candidateBarStyle_ios: false,
                ]),
                Segment(LocalizedStrings.padLeftSysKey, \.padLeftSysKeyAsKeyboardType, [
                        LocalizedStrings.padLeftSysKey_default: false,
                        LocalizedStrings.padLeftSysKey_keyboardType: true,
                    ],
                    LocalizedStrings.padLeftSysKey_description
                ),
            ]
        )
        let jyutpingSegmentationalLayoutSettingsSection = Section(
            Settings.cached.cantoneseKeyboardLayout == .initialFinal ? LocalizedStrings.jyutpingInitialFinalLayoutSettings : LocalizedStrings.jyutpingOnsetNucleusCodaLayoutSettings,
            [
                Switch(LocalizedStrings.customizeKeyColor, \.jyutpingSegmentationalLayoutSettings.customizeKeyColor),
            ] + (Settings.cached.jyutpingSegmentationalLayoutSettings.customizeKeyColor ? (
                Settings.cached.cantoneseKeyboardLayout == .initialFinal ? [
                    ColorPicker(LocalizedStrings.initialKeyColor, \.jyutpingSegmentationalLayoutSettings.initialKeyColor),
                    ColorPicker(LocalizedStrings.finalKeyColor, \.jyutpingSegmentationalLayoutSettings.finalOrNucleusKeyColor),
                ] : [
                    ColorPicker(LocalizedStrings.onsetKeyColor, \.jyutpingSegmentationalLayoutSettings.initialKeyColor),
                    ColorPicker(LocalizedStrings.nucleusKeyColor, \.jyutpingSegmentationalLayoutSettings.finalOrNucleusKeyColor),
                    ColorPicker(LocalizedStrings.codaKeyColor, \.jyutpingSegmentationalLayoutSettings.codaKeyColor),
                ]
            ) + [
                ColorPicker(LocalizedStrings.toneKeyColor, \.jyutpingSegmentationalLayoutSettings.toneKeyColor),
                ColorPicker(LocalizedStrings.punctuationKeyColor, \.jyutpingSegmentationalLayoutSettings.punctuationKeyColor),
                ColorPicker(LocalizedStrings.spaceKeyColor, \.jyutpingSegmentationalLayoutSettings.spaceKeyColor),
                ColorPicker(LocalizedStrings.systemKeyColor, \.jyutpingSegmentationalLayoutSettings.systemKeyColor),
            ] : [])
        )
        let reverseLookupSettingsSection = Section(
            LocalizedStrings.reverseLookupSettings,
            [
                Switch(LocalizedStrings.showCodeInReverseLookup, \.showCodeInReverseLookup),
                Segment(LocalizedStrings.cangjieVersion, \.cangjieVersion, [
                        LocalizedStrings.cangjieVersion_cangjie3: .cangjie3,
                        LocalizedStrings.cangjieVersion_cangjie5: .cangjie5,
                    ]
                ),
                Segment(LocalizedStrings.cangjieKeyCapMode, \.cangjieKeyCapMode, [
                        LocalizedStrings.cangjieKeyCapMode_letter: .letter,
                        LocalizedStrings.cangjieKeyCapMode_cangjieRoot: .cangjieRoot,
                    ]
                ),
            ]
        )
        
        return [
            Section(nil, [Switch(LocalizedStrings.enableDictionaryPanel, \.enableDictionaryPanel)],
                    Settings.cached.enableDictionaryPanel ? LocalizedStrings.enableDictionaryPanel_description : nil),
            Section(LocalizedStrings.inputMethodSettings, inputMethodOptions.compactMap({ $0 })),
            isPad ? padSection : nil,
            Section(
                LocalizedStrings.chineseInputSettings,
                [
                    Switch(LocalizedStrings.enablePredictiveText, \.enablePredictiveText,
                           LocalizedStrings.enablePredictiveText_description),
                    Segment(LocalizedStrings.compositionMode, \.compositionMode, [
                            LocalizedStrings.compositionMode_immediate: .immediate,
                            LocalizedStrings.compositionMode_multiStage: .multiStage,
                        ],
                        LocalizedStrings.compositionMode_description
                    ),
                    Segment(LocalizedStrings.spaceAction, \.spaceAction, [
                            LocalizedStrings.spaceAction_nextPage: .nextPage,
                            LocalizedStrings.spaceAction_insertCandidate: .insertCandidate,
                            LocalizedStrings.spaceAction_insertText: .insertText,
                    ]),
                    Segment(LocalizedStrings.showRomanizationMode, \.showRomanizationMode, [
                            LocalizedStrings.showRomanizationMode_never: .never,
                            LocalizedStrings.showRomanizationMode_always: .always,
                            LocalizedStrings.showRomanizationMode_onlyInNonCantoneseMode: .onlyInNonCantoneseMode,
                    ]),
                    Segment(LocalizedStrings.charForm, \.charForm, [
                            LocalizedStrings.charForm_traditional: .traditional,
                            LocalizedStrings.charForm_simplified: .simplified,
                    ]),
                ] + (isQwerty ? [
                    Switch(LocalizedStrings.enableCompletion, \.rimeSettings.enableCompletion),
                    Switch(LocalizedStrings.enableCorrector, \.rimeSettings.enableCorrector,
                           LocalizedStrings.enableCorrector_description, "autocorrect"),
                ] : []) + [
                    Switch(LocalizedStrings.enableSentence, \.rimeSettings.enableSentence),
                    Switch(LocalizedStrings.enableLearning, \.rimeSettings.enableLearning,
                           LocalizedStrings.enableLearning_description, "4_memory"),
                    Segment(LocalizedStrings.cantoneseKeyboardLayout, \.cantoneseKeyboardLayout, [
                            LocalizedStrings.cantoneseKeyboardLayout_qwerty: .qwerty,
                            LocalizedStrings.cantoneseKeyboardLayout_tenKeys: .tenKeys,
                            LocalizedStrings.cantoneseKeyboardLayout_initialFinal: .initialFinal,
                            LocalizedStrings.cantoneseKeyboardLayout_onsetNucleusCoda: .onsetNucleusCoda,
                        ]
                    ),
                ] + (isQwerty ? [
                    Segment(LocalizedStrings.toneInputMode, \.toneInputMode, [
                            LocalizedStrings.toneInputMode_vxq: .vxq,
                            LocalizedStrings.toneInputMode_longPress: .longPress,
                        ],
                        LocalizedStrings.toneInputMode_description, "tone_input_mode"
                    ),
                ] : [])
            ),
            Settings.cached.cantoneseKeyboardLayout.isSegmentational ? jyutpingSegmentationalLayoutSettingsSection : nil,
            isQwerty ? reverseLookupSettingsSection : nil,
            Section(
                LocalizedStrings.englishInputSettings,
                [
                    Switch(LocalizedStrings.autoCap, \.isAutoCapEnabled),
                    Switch(LocalizedStrings.smartQuote, \.isSmartQuoteEnabled,
                           LocalizedStrings.smartQuote_description),
                    Segment(LocalizedStrings.englishLocale, \.englishLocale, [
                            LocalizedStrings.englishLocale_au: .au,
                            LocalizedStrings.englishLocale_ca: .ca,
                            LocalizedStrings.englishLocale_gb: .gb,
                            LocalizedStrings.englishLocale_us: .us,
                    ]),
                ]
            ),
            Section(
                LocalizedStrings.accessibilitySettings,
                [
                    Switch(LocalizedStrings.speechFeedbackEnabledForCharacters, \.accessibilitySettings.speechFeedbackEnabledForCharacters),
                    Switch(LocalizedStrings.speechFeedbackEnabledForWords, \.accessibilitySettings.speechFeedbackEnabledForWords),
                    Switch(LocalizedStrings.speechFeedbackEnabledForDictionaryOpening, \.accessibilitySettings.speechFeedbackEnabledForDictionaryOpening),
                ]
            ),
        ].compactMap({ $0 })
    }
}
