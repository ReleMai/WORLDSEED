"""Audio belongs to explicit page changes, never to draw or hover."""
def turn(term, motion=None):
    sound = getattr(term, "_local_sound", None)
    if sound:
        sound.play("turns" if getattr(motion,"leaves",1)>1 else "paper", .37, interval=.35)
