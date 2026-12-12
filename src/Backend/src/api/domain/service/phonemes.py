"""Phonemizer (espeak) wrapper with BCP-47 to eSpeak voice resolution."""

from __future__ import annotations

from phonemizer import phonemize, separator  # type: ignore[import-untyped]

BCP47_TO_ESPEAK_LANGUAGE: dict[str, str] = {
    "pt-BR": "pt-br",
    "pt-br": "pt-br",
    "en-US": "en-us",
    "en-us": "en-us",
    "es-ES": "es",
    "es-es": "es",
    "es": "es",
}


def resolve_espeak_language(language: str = "pt-BR") -> str:
    """Map an AIRA BCP-47 locale to its eSpeak voice code."""
    return BCP47_TO_ESPEAK_LANGUAGE.get(language, "pt-br")


def phonemize_data_list(data: list[str], language: str = "pt-BR") -> list[str]:
    espeak_lang = resolve_espeak_language(language)
    return phonemize(  # type: ignore[no-any-return]
        data,
        language=espeak_lang,
        backend="espeak",
        separator=separator.Separator(phone=None, word=" ", syllable="|"),
        strip=True,
        preserve_punctuation=True,
    )
