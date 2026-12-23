import pytest

from src.allgreen.serviceapi.backend.entity.common import Deploy, Machine, healthchecks_enabled

EXAMPLE_UNIT = "allgreen__name_example__env_prod__author_itskovich__version_1.service"


@pytest.mark.unit
def test_unit_name_is_split_into_name_env_author_and_version():
    deploy = Deploy(name=EXAMPLE_UNIT, port="8090", machine=Machine(ip="127.0.0.1"))

    deploy.prepare()

    assert deploy.systemd_name == EXAMPLE_UNIT
    assert (deploy.name, deploy.env, deploy.author, deploy.version) == ("example", "prod", "itskovich", "1")
    assert deploy.url == "eureka://example[env=prod,version=1]"
    assert deploy.internal_url == "http://127.0.0.1:8090"
    assert deploy.get_name() == "example-prod"


@pytest.mark.unit
def test_an_existing_systemd_name_is_kept():
    deploy = Deploy(name=EXAMPLE_UNIT, systemd_name="custom.service")

    deploy.prepare()

    assert deploy.systemd_name == "custom.service"
    assert deploy.name == "example"


@pytest.mark.unit
def test_a_deploy_without_a_machine_gets_a_placeholder_host():
    deploy = Deploy(name=EXAMPLE_UNIT, port="8090")

    deploy.prepare()

    assert deploy.internal_url == f"http://<host_of_[{EXAMPLE_UNIT}]>:8090"


@pytest.mark.unit
def test_underscores_inside_name_env_author_and_version_are_kept():
    unit = "allgreen__name_billing_api__env_pre_prod__author_ann_lee__version_1_2.service"
    deploy = Deploy(name=unit, port="8090", machine=Machine(ip="127.0.0.1"))

    deploy.prepare()

    assert deploy.systemd_name == unit
    assert (deploy.name, deploy.env, deploy.author, deploy.version) == (
        "billing_api", "pre_prod", "ann_lee", "1_2",
    )


@pytest.mark.unit
def test_a_name_without_the_allgreen_layout_is_left_alone():
    deploy = Deploy(name="redis")

    deploy.prepare()

    assert deploy.name == "redis"
    assert deploy.systemd_name == "redis"
    assert deploy.env is None
    assert deploy.url == "eureka://redis[]"


@pytest.mark.unit
def test_eureka_url_omits_empty_parameters():
    assert Deploy(name="example", env="dev").get_url("eureka") == "eureka://example[env=dev]"
    assert Deploy(name="example", port="80", machine=Machine(ip="127.0.0.1")).get_url("https") == "https://127.0.0.1:80"


@pytest.mark.unit
@pytest.mark.parametrize("machine,expected", [
    (Machine(), True),
    (Machine(healthcheck_enabled=True), True),
    (Machine(healthcheck_enabled=False), False),
    (Machine(healthcheck_enabled=None), True),
    (object(), True),
])
def test_healthchecks_enabled_only_false_turns_checks_off(machine, expected):
    assert healthchecks_enabled(machine) is expected
