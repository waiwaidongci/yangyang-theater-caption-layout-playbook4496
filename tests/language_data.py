"""Deterministic 96-material / 8-language rollout dataset for the pre-show story.

The opening (old release key) edition holds 12 materials per language:

* 9 ``changing-language`` rows: the open/select/confirm path for each of the
  three controls (remote, touch, wheel);
* 3 ``restoring-captions`` rows: the open/enable/confirm path tagged
  ``generic`` so every control matches.

The English correction pack replaces the same 12 document ids with corrected
copy.  The Chinese re-proof draft corrects the changing path but withdraws the
three restoring rows, so its pack is incomplete; the completed Chinese final
pack re-stages all twelve corrected rows.
"""

SHELF = "caption-hall"
VENUE = "dawn-studio"
SCREEN = "seat-lcd7"
TRACK = "evening-guide"
CLOCK = 10

LANGUAGES = ("zh-cn", "en", "ja", "ko", "fr", "de", "es", "ru")

LANGUAGE_NAMES = {
    "zh-cn": "简体中文",
    "en": "English",
    "ja": "日本語",
    "ko": "한국어",
    "fr": "Français",
    "de": "Deutsch",
    "es": "Español",
    "ru": "Русский",
}

CONTROLS = ("remote", "touch", "wheel")
CHANGING_STEPS = ("open", "select", "confirm")
RESTORING_STEPS = ("open", "enable", "confirm")

OPENING_EDITION = "opening-edition"
EN_CORRECTED_EDITION = "en-corrected-edition"
ZH_REPROOF_EDITION = "zh-reproof-edition"
ZH_FINAL_EDITION = "zh-final-edition"

ACTOR = "caption-reader"
CHANNEL = "audience-help"

# Old-key copy for the remote changing-language path (asserted by scenarios).
OLD_REMOTE = {
    "zh-cn": ["按遥控器上的字幕键（CC）。", "用方向键选择简体中文。", "按遥控器中间的确认键保存。"],
    "en": ["Press the caption (CC) key on the remote.",
           "Use the arrow keys to choose English.",
           "Press the center OK key on the remote to save."],
    "ja": ["リモコンの字幕（CC）ボタンを押します。",
           "方向キーで日本語を選びます。",
           "リモコンの中央 OK ボタンで保存します。"],
    "ko": ["리모컨의 자막(CC) 버튼을 누르세요.",
           "방향키로 한국어를 선택하세요.",
           "리모컨 중앙 확인 키로 저장하세요."],
    "fr": ["Appuyez sur la touche sous-titres (CC) de la télécommande.",
           "Utilisez les flèches pour choisir le français.",
           "Appuyez sur la touche OK centrale de la télécommande pour enregistrer."],
    "de": ["Drücken Sie die Untertitel-Taste (CC) auf der Fernbedienung.",
           "Wählen Sie mit den Pfeiltasten Deutsch aus.",
           "Drücken Sie die mittlere OK-Taste der Fernbedienung zum Speichern."],
    "es": ["Pulse la tecla de subtítulos (CC) del mando a distancia.",
           "Use las flechas para elegir español.",
           "Pulse la tecla OK central del mando para guardar."],
    "ru": ["Нажмите кнопку субтитров (CC) на пульте.",
           "Стрелками выберите русский язык.",
           "Нажмите центральную кнопку OK на пульте, чтобы сохранить."],
}

# Corrected English remote path: wording fixes plus the corrected confirm flow.
EN_CORRECTED_REMOTE = [
    "Press the CC key on your remote to open the caption menu.",
    "Use the arrow buttons to highlight English.",
    "Confirm with the on-screen side key (the remote OK key also works).",
]

# Completed Chinese proofread remote path.
ZH_FINAL_REMOTE = [
    "按遥控器上的字幕键打开字幕设置。",
    "用方向键高亮“简体中文”。",
    "按屏幕侧键确认语言（遥控器 OK 键同样有效）。",
]

# Control-specific variants for the other two controls in the opening pack.
OLD_CONTROL_WORDING = {
    "touch": {
        "open": "在屏幕菜单中轻点“字幕”。",
        "select": "在语言列表中轻点目标语言。",
        "confirm": "轻点屏幕上的“确认”保存。",
    },
    "wheel": {
        "open": "转动手轮调出字幕菜单。",
        "select": "转动手轮选择语言。",
        "confirm": "按下手轮确认保存。",
    },
}

GENERIC_RESTORING_OLD = {
    "zh-cn": ["打开字幕开关。", "把字幕切回显示状态。", "确认字幕恢复。"],
    "en": ["Turn on the captions switch.", "Switch captions back on.", "Confirm that captions are restored."],
}

GENERIC_RESTORING_ZH_FINAL = [
    "在字幕设置中打开“显示字幕”。",
    "选择“恢复字幕显示”。",
    "看到字幕重新出现后按确认。",
]


def _record(language, stage, step, control, instruction):
    return {
        "heading": f"{LANGUAGE_NAMES[language]} {stage} {step} ({control})",
        "quotation": instruction,
        "venue": VENUE,
        "screen": SCREEN,
        "control": control,
        "stage": stage,
        "locale": language,
        "phase": [20, 45],
        "step": step,
        "instruction": instruction,
        "track": TRACK,
    }


def _row(document, record, operation="upsert"):
    if operation == "remove":
        return {"operation": "remove", "document": document}
    return {"operation": "upsert", "scope": "published", "starts": 10, "until": 100,
            "document": document, "record": record}


def changing_document(language, step, control):
    return f"{language}-changing-language-{step}-{control}"


def restoring_document(language, step):
    return f"{language}-restoring-captions-{step}-generic"


def _old_changing_instruction(language, step, control):
    if control == "remote":
        return OLD_REMOTE[language][CHANGING_STEPS.index(step)]
    return OLD_CONTROL_WORDING[control][step]


def opening_rows():
    """The full old release: exactly 96 accepted materials, 12 per language."""
    rows = []
    for language in LANGUAGES:
        for step in CHANGING_STEPS:
            for control in CONTROLS:
                rows.append(_row(changing_document(language, step, control),
                                 _record(language, "changing-language", step, control,
                                         _old_changing_instruction(language, step, control))))
        for index, step in enumerate(RESTORING_STEPS):
            if language in GENERIC_RESTORING_OLD:
                instruction = GENERIC_RESTORING_OLD[language][index]
            else:
                instruction = f"{LANGUAGE_NAMES[language]} restoring-captions {step} step {index + 1}"
            rows.append(_row(restoring_document(language, step),
                             _record(language, "restoring-captions", step, "generic", instruction)))
    assert len(rows) == 96, len(rows)
    return rows


def en_corrected_rows():
    """Complete corrected English pack: same 12 document ids, new copy."""
    rows = []
    for index, step in enumerate(CHANGING_STEPS):
        for control in CONTROLS:
            if control == "remote":
                instruction = EN_CORRECTED_REMOTE[index]
            elif control == "touch":
                instruction = EN_CORRECTED_REMOTE[index].replace("remote", "touch screen")
            else:
                instruction = EN_CORRECTED_REMOTE[index].replace("remote", "hand wheel")
            rows.append(_row(changing_document("en", step, control),
                             _record("en", "changing-language", step, control, instruction)))
    for index, step in enumerate(RESTORING_STEPS):
        instruction = [
            "Turn on the caption display switch.",
            "Choose restore captions on the screen menu.",
            "Confirm once English captions reappear.",
        ][index]
        rows.append(_row(restoring_document("en", step),
                         _record("en", "restoring-captions", step, "generic", instruction)))
    assert len(rows) == 12
    return rows


def zh_reproof_rows():
    """Incomplete Chinese correction draft: corrected changing path, restoring
    trio withdrawn pending re-proof (the inherited rows are removed)."""
    rows = []
    for index, step in enumerate(CHANGING_STEPS):
        for control in CONTROLS:
            if control == "remote":
                instruction = ZH_FINAL_REMOTE[index]
            elif control == "touch":
                instruction = ZH_FINAL_REMOTE[index].replace("遥控器", "触屏").replace("OK 键", "屏幕确认")
            else:
                instruction = ZH_FINAL_REMOTE[index].replace("遥控器", "手轮").replace("OK 键", "手轮确认")
            rows.append(_row(changing_document("zh-cn", step, control),
                             _record("zh-cn", "changing-language", step, control, instruction)))
    for step in RESTORING_STEPS:
        rows.append(_row(restoring_document("zh-cn", step), None, operation="remove"))
    assert len(rows) == 12
    return rows


def zh_final_rows():
    """Completed Chinese proofread pack: all twelve corrected rows."""
    rows = []
    for index, step in enumerate(CHANGING_STEPS):
        for control in CONTROLS:
            if control == "remote":
                instruction = ZH_FINAL_REMOTE[index]
            elif control == "touch":
                instruction = ZH_FINAL_REMOTE[index].replace("遥控器", "触屏").replace("OK 键", "屏幕确认")
            else:
                instruction = ZH_FINAL_REMOTE[index].replace("遥控器", "手轮").replace("OK 键", "手轮确认")
            rows.append(_row(changing_document("zh-cn", step, control),
                             _record("zh-cn", "changing-language", step, control, instruction)))
    for index, step in enumerate(RESTORING_STEPS):
        rows.append(_row(restoring_document("zh-cn", step),
                         _record("zh-cn", "restoring-captions", step, "generic",
                                 GENERIC_RESTORING_ZH_FINAL[index])))
    assert len(rows) == 12
    return rows


def grant_payload(actor=ACTOR):
    return {"shelf": SHELF, "actor": actor, "expected_epoch": 0, "expires": 200,
            "role": "coordinator", "channels": [CHANNEL], "scopes": ["published"],
            "sponsor": "none"}


def language_query(language="en", *, control="remote", firmware=26, alternatives=None,
                   stage="changing-language", words=None):
    return {"words": words or f"caption language {control}",
            "venue": VENUE, "screen": SCREEN, "control": control, "stage": stage,
            "locale": language, "languages": alternatives or [], "firmware": firmware}


def seed_opening(app, *, register=True):
    """Open the shelf, grant the reader and publish the 96-row old key."""
    app.dispatch("open-evidence-shelf", {"shelf": SHELF, "clock": CLOCK})
    app.dispatch("register-audience", grant_payload())
    if register:
        app.dispatch("register-caption-languages", {
            "shelf": SHELF,
            "languages": [{"language": code, "name": LANGUAGE_NAMES[code]} for code in LANGUAGES],
        })
    staged = app.dispatch("stage-caption-guide-layouts", {
        "shelf": SHELF, "edition": OPENING_EDITION, "expected_generation": 0,
        "rows": opening_rows(),
    })[0]
    assert staged["accepted"] == 96, staged
    assert staged["rejected"] == [], staged["rejected"]
    published = app.dispatch("publish-caption-guide-layouts", {
        "shelf": SHELF, "edition": OPENING_EDITION, "expected_generation": 0})[0]
    assert published["generation"] == 1, published
    return {"staged": staged, "published": published}
