"""
Load test (design doc §9): p95 under 500 ms for GET /jobs, GET /match/{id} and GET /stats with 200 users.

Run against a staging copy, never the live site (it would spend the free plan's limits and send alerts):
    pip install locust
    PROFILE_ID=<id> PROFILE_TOKEN=<token> locust -f loadtest/locustfile.py --host https://<staging-api> \
        --users 200 --spawn-rate 20 --run-time 5m --headless --csv loadtest/result
The profile id and token come from a test account on that staging copy (the token is the X-Profile-Token the
site keeps in localStorage after signing in). Without them, only /jobs and /stats are tested.
"""
import os

from locust import HttpUser, between, task

PROFILE_ID = os.getenv("PROFILE_ID", "")
PROFILE_TOKEN = os.getenv("PROFILE_TOKEN", "")


class JobSeeker(HttpUser):
    wait_time = between(1, 5)  # a person reading a page between clicks

    @task(3)
    def browse(self):
        self.client.get("/jobs?limit=50", name="/jobs")

    @task(1)
    def stats(self):
        self.client.get("/stats")

    @task(3)
    def matches(self):
        if PROFILE_ID and PROFILE_TOKEN:
            self.client.get(f"/match/{PROFILE_ID}", headers={"X-Profile-Token": PROFILE_TOKEN}, name="/match/{id}")
