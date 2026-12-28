"""Display preferences only. Weather and physiology always use Celsius."""
_unit = 'Celsius'


def set_unit(unit):
    global _unit
    _unit = 'Fahrenheit' if unit == 'Fahrenheit' else 'Celsius'


def display_temperature(temp_c):
    if _unit == 'Fahrenheit':
        return f'{round(temp_c * 9 / 5 + 32)}°F'
    return f'{temp_c}°C'
