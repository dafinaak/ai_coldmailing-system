"""Connections to the Lead Engine database."""
from contextlib import contextmanager
import os

from sqlalchemy import create_engine
from sqlalchemy.engine import Engine, make_url
from sqlalchemy.orm import Session

from lead_engine import settings

_engines = {}


def engine(url=None) -> Engine:
    """The engine of this process for one database.

    Kept per process id on purpose: a worker process that was forked gets
    an engine of its own and never talks over its parent's connections.
    """
    url = (settings.database_url(settings.load()) if url is None
           else make_url(url))
    key = (os.getpid(), url)
    if key not in _engines:
        # pool_pre_ping: a connection that died while idle (database
        # restarted) is replaced instead of failing the next query.
        _engines[key] = create_engine(url, pool_pre_ping=True)
    return _engines[key]


@contextmanager
def session(url=None):
    """A session; the caller commits."""
    with Session(engine(url)) as opened:
        yield opened
