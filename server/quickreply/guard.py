"""Spots messages that look like they hold a password or a code, so they don't go to a model. Nor do those that
disappear, as a model's owner may keep what it's asked for longer.

It only knows words and shapes, so it misses some and stops some that are harmless. Say so wherever it's described.
"""

import re

WORDS = re.compile(
    r"\b(pass(word|code|phrase|wd)s?|pwd|cvv2?|cvc2?|otp|2fa|mfa|(seed|recovery) (phrase|words|key|code)s?"
    r"|(verification|security|one[- ]?time|log[- ]?in|sign[- ]?in|authentication|authenticator|access|backup) (pin|code|key)s?"
    r"|passwor[dt]|passwort|kennwort|contrase(ñ|n)a|mot de passe|senha|wachtwoord|parola d'ordine|has(ł|l)o)\b"
    r"|密码|密碼|验证码|驗證碼|パスワード|認証コード|비밀번호|인증번호|пароль|كلمة المرور", re.I)
# "Pin" is an everyday word, so it takes more than that.
PIN = re.compile(r"\bPINs?\b|(?i:\b(my|your|his|her|our|their|card|bank|phone|door|gate|alarm|sim)('s)? pins?\b(?! (it|that|this|them|up|board|to|on)\b)"
                 r"|\bpin ?(code|number|no\.?|is|was|:|=|#|\d))")
DIGITS = r"(?<![\d.,:/$£€])\d(?:[ -]?\d){%s}(?![\d/:]|[.,]\d)"
LONG = re.compile(DIGITS % "3,9")
EVERYDAY = "(?<!zip )(?<!post )(?<!area )(?<!postal )(?<!country )(?<!dress )(?<!error )"  # Codes that are no secret.
CODE = re.compile(EVERYDAY + r"\b(code|codes|código|codigo|codice|kod|kode)\b|\bкод\b|コード|코드", re.I)
SPELLED = re.compile(r"(?i:%s\bcode(?: is|:)) *(?=[A-Z0-9-]*\d)[A-Z0-9-]{4,12}\b" % EVERYDAY)
ASKS = re.compile(r"\b(send|give|tell|text|share|read|forward|what'?s|what is|what was)\b[^.!?\n]{0,30}\b(the|your|that|my) code\b", re.I)
SIGN_IN = re.compile(r"\b(log(ging)? ?in|sign(ing)? ?in|verify|authenticate|don'?t share|do not share|expires? in)\b", re.I)
SIX = re.compile(DIGITS % "4,7")
CARD = re.compile(r"(?<!\d)\d(?:[ -]?\d){12,18}(?!\d)")
ALONE = re.compile(r"\W*(?:[A-Z]{1,3}-)?\d(?:[ -]?\d){5,7}\W*")  # Just six to eight digits. Years and times are shorter.
NEXT = 3  # How many messages after one of these may be the password itself.


def secret(text):
    """Whether one message looks like it holds a password or code, or asks for one."""
    text = text.replace("\u2019", "'")
    return bool(WORDS.search(text) or PIN.search(text) or CARD.search(text) or ALONE.fullmatch(text) or SPELLED.search(text) or ASKS.search(text)
                or CODE.search(text) and LONG.search(text) or SIGN_IN.search(text) and SIX.search(text))


def withheld(messages):
    """The IDs of those that mustn't go to a model, whoever wrote them. That includes a single word soon after one that
    mentions a password or a code, as that's often the password."""
    out, since = set(), NEXT + 1
    for m in messages:
        text = m.text.strip()
        if m.until:
            out.add(m.id)
        if secret(text):
            out.add(m.id)
            since = 0
        elif CODE.search(text):
            since = 0
        elif since < NEXT:
            since += 1
            if len(text) >= 4 and not re.search(r"\s", text) and (re.search(r"\d", text) or re.search(r"\w[A-Z]", text) or not re.fullmatch(r"\w+\W*", text)):
                out.add(m.id)
    return out


def beside(messages, held):
    """The IDs of photos sent beside one of those, which may show what it's about."""
    close = {messages[j].id for i, m in enumerate(messages) if m.id in held for j in range(max(0, i - 2), min(len(messages), i + 3))}
    return {m.id for m in messages if m.picture and m.id in close}
