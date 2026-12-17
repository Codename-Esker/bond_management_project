import os

from celery import Celery

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
broker = os.environ.get("BOND_REDIS", "redis://redis:6379/0")
app = Celery("bond", broker=broker, include=["customers.tasks"])
app.conf.update(
    task_ignore_result=True,
    task_publish_retry=False,
    broker_connection_retry_on_startup=True,
    broker_transport_options={"socket_connect_timeout": 2, "socket_timeout": 3},
    worker_prefetch_multiplier=1,
    worker_hijack_root_logger=False,
    timezone="Asia/Seoul",
)
