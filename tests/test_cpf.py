import pytest

from auth.cpf import normalize_cpf
from conftest import ACTIVE_CPF, generated_cpf, masked


@pytest.mark.parametrize("raw", [ACTIVE_CPF, masked(ACTIVE_CPF), f"  {ACTIVE_CPF} ", f"\t{masked(ACTIVE_CPF)}\n"])
def test_accepts_the_same_forms_as_the_application(raw):
    assert normalize_cpf(raw) == ACTIVE_CPF


def test_accepts_a_check_digit_of_zero():
    cpf = generated_cpf("000000001")
    assert normalize_cpf(cpf) == cpf


@pytest.mark.parametrize(
    "raw",
    [
        None,
        "",
        "   ",
        12345678909,
        ["12345678909"],
        ACTIVE_CPF[:-1],  # 10 digits
        ACTIVE_CPF + "0",  # 12 digits
        ACTIVE_CPF[:-1] + str((int(ACTIVE_CPF[-1]) + 1) % 10),  # wrong second check digit
        ACTIVE_CPF[:-2] + str((int(ACTIVE_CPF[-2]) + 1) % 10) + ACTIVE_CPF[-1],  # wrong first check digit
        "111.111.111-11",  # repeated digits pass the check-digit rule but are rejected
        "00000000000",
        "123.45678909",  # partial mask
        "123-456-789.09",
        "123.456.789/09",
        "11.222.333/0001-81",  # valid CNPJ: legal entities are out of scope
        "11222333000181",
        "１２３４５６７８９０９",  # full-width digits are not ASCII digits
    ],
)
def test_rejects_anything_else(raw):
    assert normalize_cpf(raw) is None
