"""Publish a VM pulse and a separate Discord pulse, without Discord credentials."""
import subprocess
import time
from datetime import datetime, timezone
from urllib.request import Request, urlopen
import json


def healthy():
    output = subprocess.check_output([
        "systemctl", "show", "volleyball.service", "-p", "ActiveState",
        "-p", "WatchdogTimestampMonotonic", "-p", "ActiveEnterTimestampMonotonic"
    ], text=True, timeout=8)
    props = dict(line.split("=", 1) for line in output.splitlines())
    last = int(props["WatchdogTimestampMonotonic"] or 0)
    start = int(props["ActiveEnterTimestampMonotonic"] or 0)
    return (props["ActiveState"] == "active" and last > start
            and 0 <= time.monotonic() - last / 1e6 < 100)


def main():
    from oci.auth.signers import InstancePrincipalsSecurityTokenSigner
    from oci.monitoring import MonitoringClient
    from oci.monitoring.models import PostMetricDataDetails, MetricDataDetails, Datapoint
    req = Request("http://169.254.169.254/opc/v2/instance/",
                  headers={"Authorization": "Bearer Oracle"})
    with urlopen(req, timeout=5) as response:
        info = json.load(response)
    signer = InstancePrincipalsSecurityTokenSigner()
    client = MonitoringClient({}, signer=signer, timeout=(5, 15),
        service_endpoint=f"https://telemetry-ingestion.{signer.region}.oraclecloud.com")
    while True:
        names = ["VmHeartbeat"]
        if healthy():
            names.append("DiscordHeartbeat")
        now = datetime.now(timezone.utc)
        metrics = [MetricDataDetails(namespace="volleyball_bot", name=name,
                    compartment_id=info["compartmentId"], dimensions={"resourceId": info["id"]},
                    datapoints=[Datapoint(timestamp=now, value=1)]) for name in names]
        result = client.post_metric_data(PostMetricDataDetails(metric_data=metrics))
        if result.data.failed_metrics_count:
            raise RuntimeError("Oracle rejected a heartbeat")
        print("Published", *names, flush=True)
        time.sleep(60)


if __name__ == "__main__":
    main()
