import pytest

from matchdata import pipeline, samples
from matchdata.database import connect
from matchdata.source import FileSource


@pytest.fixture(scope="session")
def sample_set(tmp_path_factory):
    """Arquivos de exemplo gerados uma vez, com o gabarito das partidas."""
    root = tmp_path_factory.mktemp("samples")
    return root, samples.generate(root)


@pytest.fixture
def source(sample_set):
    return FileSource(sample_set[0])


@pytest.fixture
def expected(sample_set):
    return sample_set[1]


@pytest.fixture
def engine(tmp_path):
    return connect(f"sqlite:///{tmp_path / 'test.db'}")


@pytest.fixture
def loaded(engine, source):
    """Banco com o pipeline completo executado uma vez."""
    report = pipeline.run(engine, source, source.available_days())
    return engine, report
