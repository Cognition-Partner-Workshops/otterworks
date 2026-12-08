import os


def get_backend():
    backend = os.getenv("BILLING_BACKEND", "postgres").lower()
    if backend == "oracle":
        from . import oracle

        return oracle
    if backend == "mongodb":
        from . import mongodb

        return mongodb
    from . import postgres

    return postgres


def backend_name():
    return get_backend().NAME
