import itertools

import pytest
from app.versions import parse_version

# Each entry is older than the next; versions listed together are the same version.
ORDER = {
    "plain": [["0.0.0"], ["0.0.1"], ["1.9.0"], ["1.10.0"], ["2.0.0"], ["999999999.0.0"]],
    "wren": [
        ["1.3.9"], ["1.4.0--"], ["1.4.0-0a"], ["1.4.0-RC"], ["1.4.0-alpha"], ["1.4.0-alpha.beta"],
        ["1.4.0-alpha.1", "1.4.0-alpha.1+007.x-1"], ["1.4.0-alpha.1.0"], ["1.4.0-rc.2", "1.4.0-rc.2+exp.7"],
        ["1.4.0-rc.10"], ["1.4.0-0"], ["1.4.0-0.a"], ["1.4.0-2"], ["1.4.0-10"],
        ["1.4.0", "1.4.0+exp.7", "1.4.0+-"], ["1.4.1-a"], ["1.10.0"],
    ],
    "heron": [
        ["0"], ["1.4.2"], ["2.0.dev0", "2.dev0"], ["2.0.dev10"], ["2.0a0"], ["2.0a1"], ["2.0b0"], ["2.0rc1"],
        ["2.0rc10"], ["2", "2.0", "2.0.0.0.0", "0!2.0"], ["2.0.post0"], ["2.0.post3"], ["2.0.0.0.1"],
        ["2.0.1.dev0"], ["2.1"], ["2.10"], ["1!0.3"], ["10!0"],
    ],
    "crane": [
        ["0~~"], ["0~"], ["0", "00", "0-0", "0-00", "0:0"], ["0.9~rc1-1"], ["0.9"], ["1.2~~a"], ["1.2~"],
        ["1.2~rc1"], ["1.2-~"], ["1.2", "1.2-0", "1.02", "0:1.2"], ["1.2-0a"], ["1.2-0."], ["1.2-0+"],
        ["1.2-1"], ["1.2-3"], ["1.2-10"], ["1.2-a"], ["1.2Z"], ["1.2a~"], ["1.2a", "1.2a0"], ["1.2a1"],
        ["1.2ab"], ["1.2b"], ["1.2.~"], ["1.2.", "1.2.0"], ["1.2.a"], ["1.2+"], ["1.10+dfsg.1"],
        ["2:0.9~rc1-1"],
    ],
}
INVALID = {
    "plain": ["1.0", "1.0.0-rc", "1.0.0+b", "01.0.0", "1.0.0\n", "1.0.0000000000", "1.0.1234567890"],
    "wren": ["1.0", "v1.0.0", "1.0.0-", "1.0.0+", "1.0.0-a..b", "1.0.0-01", "1.0.0-a.1234567890", "1.0.0-a_b",
             "1.0.0+a+b", "1.0.0-é", "1.0.0-a\n", "1.0.0+", "01.0.0", "1.0.0-" + "a" * 59],
    "heron": ["", "1.2.3.4.5.6", "1.", ".1", "01.0", "1!", "!1", "01!1", "1.0rc", "1.0rc01", "1.0-rc1",
              "1.0a1.dev1", "1.0.rc1", "1.0post1", "1.0dev1", "1.0A1", "1:1.0", "1.0 ", "1.1234567890"],
    "crane": ["", "a1", "~1", ":1", "01:1", "1:", "1-", "1-2-3", "1_2", "1:2:3", "1.0000000001",
              "1-1234567890", "1.0\n", "1.٣", "1" + ".1" * 32],
}
LONGEST = {"wren": "1.0.0-" + "a" * 58, "crane": "1" + ".1" * 31 + "a"}


@pytest.mark.parametrize("ecosystem", ORDER)
def test_order(ecosystem):
    ranked = [(rank, parse_version(ecosystem, text))
              for rank, same in enumerate(ORDER[ecosystem]) for text in same]
    for (rank, a), (other_rank, b) in itertools.product(ranked, repeat=2):
        assert (a < b, a <= b, a == b, a >= b, a > b) == (
            rank < other_rank, rank <= other_rank, rank == other_rank, rank >= other_rank, rank > other_rank
        ), (a, b)
        if rank == other_rank:
            assert hash(a) == hash(b)


@pytest.mark.parametrize("ecosystem,text", [(e, text) for e, texts in INVALID.items() for text in texts])
def test_invalid(ecosystem, text):
    with pytest.raises(ValueError):
        parse_version(ecosystem, text)


@pytest.mark.parametrize("ecosystem", LONGEST)
def test_longest(ecosystem):
    assert len(LONGEST[ecosystem]) == 64
    assert parse_version(ecosystem, LONGEST[ecosystem]).text == LONGEST[ecosystem]
    with pytest.raises(ValueError):
        parse_version(ecosystem, LONGEST[ecosystem] + "a")
