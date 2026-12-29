import numpy as np

from vozonda_api.score import ROLES, THEMES, catalog, synth


def test_every_arrangement_renders_offline():
    fingerprints = set()
    tracks = catalog()
    assert len(THEMES) == 30 and len(tracks) == 210 and {t['role'] for t in tracks.values()} == set(ROLES)
    for key, info in tracks.items():
        audio = synth(key)
        assert abs(len(audio) / 24000 - info['duration']) < .001
        assert .02 < np.std(audio) < .4 and np.max(np.abs(audio)) < .9
        assert abs(audio[0]) + abs(audio[-1]) < .001
        fingerprints.add(audio[::997].tobytes())
    assert len(fingerprints) == len(tracks)
