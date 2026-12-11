#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Project: CEMIS (Community Emission Modeling Information System)
Author: CEMIS Dev Group
License: Apache License 2.0 with Commons Clause - Non-commercial use only
"""

"""Wakeup notifications for the CaaS job queue.

Job ownership and state live in the database (see services.store.jobs), so the
message broker is not the queue: it only tells idle workers that something was
enqueued, replacing a fixed poll interval with an immediate wakeup.

Consequences of that split, which is why swapping brokers is cheap:

* a lost notification is harmless - the worker polls again after ``timeout``
* a duplicated notification is harmless - claiming is guarded in SQL
* the broker may be absent entirely, in which case ``PollNotifier`` is used and
  latency is bounded by the poll interval

``MqttNotifier`` targets EMQX and any other MQTT 3.1.1/5 broker. paho is imported
lazily so that environments without the dependency (or without a broker) keep
working with the polling fallback.
"""

import logging
import threading

logger = logging.getLogger(__name__)

JOB_TOPIC_DEFAULT = "cemis/job/queued"


class JobNotifier:
    """Notification channel interface for enqueue events."""

    name = "none"

    def notify(self, job_id=None, sector=None):
        """Announce that a job became available."""

    def wait(self, timeout):
        """Block until notified.

        Returns:
            bool: True when woken by a notification, False on timeout
        """
        threading.Event().wait(timeout)
        return False

    def close(self):
        """Release any transport resources."""


class PollNotifier(JobNotifier):
    """No broker: idle workers simply sleep for the poll interval."""

    name = "poll"


class MqttNotifier(JobNotifier):
    """MQTT publisher/subscriber used as a low latency wakeup channel."""

    name = "mqtt"

    def __init__(self, host="127.0.0.1", port=1883, user="", password="",
                 topic=JOB_TOPIC_DEFAULT, keepalive=30):
        """
        Raises:
            RuntimeError: when the paho-mqtt package is unavailable
        """
        try:
            import paho.mqtt.client as mqtt
        except ImportError as e:
            raise RuntimeError(
                "MQTT notifications require paho-mqtt: pip install paho-mqtt") from e

        import uuid
        self.topic = topic
        self._event = threading.Event()
        self._connected = False
        self._lock = threading.Lock()
        self._client = mqtt.Client(client_id="cemis-%s" % uuid.uuid4().hex[:8])
        if user:
            self._client.username_pw_set(user, password or None)
        self._client.on_connect = self._on_connect
        self._client.on_message = self._on_message
        self._client.on_disconnect = lambda c, u, r, *a: setattr(self, "_connected", False)

        try:
            self._client.connect(host, int(port), keepalive)
        except OSError as e:
            raise RuntimeError("Could not connect to MQTT broker %s:%s (%s)"
                              % (host, port, e)) from e
        self._client.loop_start()

    def _on_connect(self, client, userdata, flags, rc, *args):
        if rc != 0:
            logger.warning("MQTT broker refused the connection (rc=%s)", rc)
            return
        self._connected = True
        # Subscribe only in the connection callback: the broker drops the
        # subscription when the session reconnects, so this must happen again.
        client.subscribe(self.topic, qos=1)
        logger.info("Subscribed to MQTT topic %s", self.topic)

    def _on_message(self, client, userdata, message):
        self._event.set()

    def notify(self, job_id=None, sector=None):
        if not self._connected:
            logger.debug("MQTT not connected, skipping job notification")
            return False
        payload = "%s %s" % (job_id or "", sector or "")
        try:
            self._client.publish(self.topic, payload, qos=1)
            return True
        except Exception as e:  # pragma: no cover - broker specific
            logger.warning("Failed to publish job notification: %s", e)
            return False

    def wait(self, timeout):
        self._event.clear()
        woke = self._event.wait(timeout)
        if woke:
            self._event.clear()
        return bool(woke)

    def close(self):
        try:
            self._client.loop_stop()
            self._client.disconnect()
        except Exception:  # pragma: no cover
            pass


def build_notifier(config=None):
    """Create the notifier described by the configuration, with a safe fallback.

    A missing dependency or an unreachable broker degrades to polling instead of
    taking the service down, because notifications only affect latency.
    """
    if config is None:
        try:
            import config as _config
            config = _config
        except ImportError:  # pragma: no cover
            config = None

    backend = (getattr(config, "JOB_NOTIFY_BACKEND", "none") or "none").lower()
    if backend in ("", "none", "poll"):
        return PollNotifier()
    if backend == "mqtt":
        try:
            return MqttNotifier(
                host=getattr(config, "MQTT_HOST", "127.0.0.1"),
                port=getattr(config, "MQTT_PORT", 1883),
                user=getattr(config, "MQTT_USER", ""),
                password=getattr(config, "MQTT_PASSWORD", ""),
                topic=getattr(config, "MQTT_TOPIC", JOB_TOPIC_DEFAULT))
        except RuntimeError as e:
            logger.warning("Falling back to polling notifications: %s", e)
            return PollNotifier()
    logger.warning("Unknown notification backend %r, using polling", backend)
    return PollNotifier()
