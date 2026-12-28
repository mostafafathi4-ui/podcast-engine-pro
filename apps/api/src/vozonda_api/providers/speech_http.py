"""Single-voice OpenAI-compatible speech adapter."""

from ..plugins.types import Permission, PluginKind, PluginMeta

META = PluginMeta(
    id='speech_http', kind=PluginKind.TTS_ENGINE, label='صدای سفارشی (سازگار با OpenAI)',
    permissions=frozenset({Permission.NETWORK, Permission.SUBPROCESS}),
    supports_instructions=False, supports_emotion_instructions=False,
    supports_paralinguistic_tags=False, ui_badge='HTTP',
    ui_fix_hint='در مدیریت سرویس‌های صدا یک سرویس انتخاب کنید',
    renderer='render_speech_http.py', license='Provider terms apply',
)
SPEAKERS = [{'id': 'profile', 'label': 'صدای پروفایل', 'native': 'auto'}]


def is_installed() -> bool:
    from ..provider_profiles import selected

    return selected('tts') is not None


def renderer_env() -> dict[str, str]:
    from ..provider_profiles import selected

    row = selected('tts')
    if not row:
        raise ValueError('No speech profile selected')
    return {'SPEECH_HTTP_'+k.upper(): row[k] for k in ('base', 'selected', 'voice', 'key')}
