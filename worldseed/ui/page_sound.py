"""Audio belongs to explicit page changes, never to draw or hover."""
def turn(term):
    sound = getattr(term, "_local_sound", None)
    if sound:
        sound.play("paper", .37, interval=.65)
