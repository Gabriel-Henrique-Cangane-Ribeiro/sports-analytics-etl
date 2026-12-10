import shutil

import pytest

from sportsdata import pipeline, samples
from sportsdata.database import connect
from sportsdata.source import FileSource
from sportsdata.sports import SPORTS


@pytest.fixture(scope="session")
def sample_set(tmp_path_factory):
    """Arquivos de exemplo gerados uma vez, com o gabarito das partidas por esporte."""
    root = tmp_path_factory.mktemp("samples")
    return root, samples.generate(root)


@pytest.fixture
def sources(sample_set):
    return {key: FileSource(sample_set[0] / key) for key in SPORTS}


@pytest.fixture
def feeds(sources):
    return [
        pipeline.Feed(SPORTS[key], source, source.available_days())
        for key, source in sources.items()
    ]


@pytest.fixture
def expected(sample_set):
    return sample_set[1]


@pytest.fixture(scope="session")
def baseline(sample_set, tmp_path_factory):
    """Banco carregado uma única vez; cada teste trabalha em uma cópia do arquivo."""
    path = tmp_path_factory.mktemp("baseline") / "baseline.db"
    engine = connect(f"sqlite:///{path}")
    sources = {key: FileSource(sample_set[0] / key) for key in SPORTS}
    report = pipeline.run(
        engine,
        [
            pipeline.Feed(SPORTS[key], source, source.available_days())
            for key, source in sources.items()
        ],
    )
    engine.dispose()
    return path, report


@pytest.fixture
def loaded(baseline, tmp_path):
    """Banco com o pipeline completo já executado para os dois esportes."""
    path, report = baseline
    copy = tmp_path / "test.db"
    shutil.copy(path, copy)
    return connect(f"sqlite:///{copy}"), report
