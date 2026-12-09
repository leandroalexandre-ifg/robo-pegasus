import pytest


@pytest.fixture(autouse=True)
def _sem_classificador_por_sentido(monkeypatch):
    """A configuração lida do ambiente (a API nos testes) não carrega o modelo de
    embeddings de verdade; test_sentido.py testa a camada com um codificador falso."""
    monkeypatch.setenv("PEGASUS_SENTIDO_MODELO", "")
