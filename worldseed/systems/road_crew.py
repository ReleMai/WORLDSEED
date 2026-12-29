"""Stable wagon crew identity before and after a charter breaks ranks."""
from hashlib import blake2b


def variant(uid, role, index):
    key=f'caravan-livery:{uid}:{role}:{index}'.encode()
    return int.from_bytes(blake2b(key,digest_size=4).digest(),'big')


def captain(identity, key):
    name=identity.partition(' ')[0]
    female=name in ('Bryn','Ida','Maris','Yara','Enna','Petra')
    male=name in ('Cato','Oren','Tomas','Lucan','Hugo')
    return ('female' if female or not male and key&16 else 'male'), 32+key%24


def passenger(uid, duty):
    """The permanent name, sex and age correspond to the same manifest slot."""
    key=variant(uid,duty,0)
    return f'escort:{uid}:{duty}', ('female' if key&1024 else 'male'), 24+key%31
