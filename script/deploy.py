from src import PMPool
from moccasin.boa_tools import VyperContract


def deploy() -> VyperContract:
    pm_pool: VyperContract = PMPool.deploy()
    return pm_pool


def moccasin_main() -> VyperContract:
    return deploy()
