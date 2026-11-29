import base64

from conftest import load

lan = load("lan")


def _xor(data):
    c = 0
    for b in data:
        c ^= b
    return c


def test_segment_mask():
    assert lan.segment_mask([0, 1, 9]) == [0b11, 0b10]
    assert lan.segment_mask([17]) == [0, 0, 0b10]


def test_color_packet_15():
    pkt = lan.build_segment_color_packet((255, 0, 128), [0, 2])
    assert len(pkt) == 20
    assert list(pkt[:7]) == [0x33, 0x05, 0x15, 0x01, 255, 0, 128]
    assert list(pkt[12:14]) == [0b101, 0]
    assert pkt[19] == _xor(pkt[:19])


def test_color_packet_0b():
    pkt = lan.build_segment_color_packet((1, 2, 3), [15], "33_05_0b")
    assert list(pkt[:8]) == [0x33, 0x05, 0x0B, 1, 2, 3, 0, 0x80]
    assert pkt[19] == _xor(pkt[:19])


def test_brightness_packet():
    pkt = lan.build_segment_brightness_packet(150, [3])
    assert list(pkt[:7]) == [0x33, 0x05, 0x15, 0x02, 100, 0b1000, 0]


def test_encode():
    pkt = lan.build_segment_brightness_packet(50, [0])
    assert base64.b64decode(lan.encode_packets([pkt])[0]) == pkt
