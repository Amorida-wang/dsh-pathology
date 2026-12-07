from calculator import add, divide, multiply

def test_add():
    assert add(2, 3) == 5

def test_divide():
    assert divide(6, 2) == 3.0
    assert divide(1, 0) is None

def test_multiply():
    assert multiply(3, 4) == 12
