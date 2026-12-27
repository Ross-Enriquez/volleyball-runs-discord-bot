# Move the volleyball worker to Oracle

Keep Firestore and the Discord application. Run only one worker at a time.
This setup targets a fresh Ubuntu 24.04 VM with the default ubuntu user.

## Create the VM

1. [Sign up](https://www.oracle.com/cloud/free/) or sign in. Choose a nearby home region carefully. Always Free compute must run there.
2. Open Compute → Instances → Create instance. Choose Canonical Ubuntu 24.04 LTS and VM.Standard.A1.Flex with 1 OCPU and 2 GB RAM. Use an Always Free eligible image and shape, default boot disk, no additional disks or paid extras. Check available free allowances and cost before creating. If capacity is unavailable, try another availability domain in your home region or retry later.
3. Use a public subnet with an internet gateway, outbound internet access and a public IPv4 address. Allow inbound TCP 22 from your current public IP with /32. Remove any broader SSH rule on this new dedicated network. The bot needs no inbound web ports.
4. Generate a key pair and save the private key on your Mac. Keep it private. Once Running, copy the public IPv4 address.

See [Oracle creation instructions](https://docs.oracle.com/en-us/iaas/Content/Compute/Tasks/launchinginstance.htm) and [free limits and idle reclamation](https://docs.oracle.com/en-us/iaas/Content/FreeTier/freetier_topic-Always_Free_Resources.htm).

## Prepare from the project directory on your Mac

Replace the three example values. Use the actual downloaded key path.

```bash
heroku login
heroku apps
APP="your-heroku-app"
IP="your-vm-public-ip"
KEY="$HOME/Downloads/your-private.key"
chmod 600 "$KEY"
ssh -i "$KEY" ubuntu@"$IP" 'uname -m; python3 --version'
bash deploy/prepare.sh "$APP" "$IP" "$KEY"
```

Confirm the SSH destination belongs to your instance before accepting the host key. Expect aarch64 and Python 3.12. The script copies the local source including config.py, installs dependencies and transfers only TOKEN and the Firebase settings over SSH into a private JSON file at ~/volleyball/.env. It checks reminders/day_before without connecting to Discord or writing to Firestore. If it fails, leave Heroku running and fix the error first. Never paste config output into chat.

## Switch workers

After the Firestore check passes, choose a quiet time away from a scheduled reminder. Confirm worker is the only bot process and note its original size and count.

```bash
heroku ps --app "$APP"
heroku ps:scale worker=0 --app "$APP"
heroku ps --app "$APP"
```

Wait until there is no running worker. Then start Oracle.

```bash
ssh -i "$KEY" ubuntu@"$IP" 'sudo systemctl enable --now volleyball'
ssh -i "$KEY" ubuntu@"$IP" 'sudo journalctl -u volleyball -n 50 --no-pager'
```

Look for “We have logged in as” and try `$leaderboard` in the usual Discord channel. Check that it responds once. Verify the next scheduled reminder. The service restarts after crashes and reboots. It cannot recover a reclaimed VM. A reminder missed during downtime will not be replayed.

## Roll back or finish billing

To roll back, stop Oracle first and confirm the service is inactive. If SSH fails, stop the VM in Oracle and confirm it has stopped before restoring Heroku.

```bash
ssh -i "$KEY" ubuntu@"$IP" 'sudo systemctl disable --now volleyball; sudo systemctl is-active volleyball'
heroku ps:scale worker=1 --app "$APP"
```

After a successful move, check Heroku billing and paid add-ons. Scaling to zero does not cancel an [Eco subscription](https://devcenter.heroku.com/articles/eco-dyno-hours). Unsubscribe under account billing only if no other app needs it. Keep the Heroku app until you have a secure backup of its settings and are comfortable with the new host.

## Live Toronto monitoring and recovery

Production uses the Always Free AMD E2.1.Micro (Ubuntu 24.04 Minimal,
x86_64) because A1 was out of capacity. The SSH key is
`~/.ssh/volleyball-oracle`. The public subnet allows inbound SSH only
from the original client IPv4 address. Update the source /32 if it changes.

- The bot reports to systemd every 30 seconds after successful initialization
  when Discord is ready and latency is under 90 seconds. Five minutes without
  a watchdog update triggers a restart. RestartSec is 20 seconds.
- volleyball-monitor reads the watchdog timestamp, without reading .env.
  Every minute it publishes VmHeartbeat and, for a fresh watchdog timestamp,
  DiscordHeartbeat in the volleyball_bot namespace using the VM identity.
- Oracle Monitoring watches each stream separately. Five-minute absence
  windows trigger the volleyball-health email topic. Delivery can lag.
  Both missing can mean VM, network, or publisher failure. Discord alone
  suggests checking the bot. An absence alarm can reset after 72 hours
  without recovery. Verify fresh data in Metrics Explorer after long outages.
- Oracle Resource Scheduler runs volleyball-hourly-start against this
  exact VM. **Disable the schedule before intentionally stopping the VM.**
  It cannot restore a terminated instance or guarantee capacity. The
  VolleyballHealthRecovery IAM policy is bound to the VM and schedule
  IDs. Do not retarget the schedule. Its principal has tenancy-wide
  instance read and power permissions. A replacement requires updating
  the policy, alarm resource IDs and schedule.

On the VM, inspect both services without exposing credentials:

```bash
systemctl status volleyball volleyball-monitor
sudo journalctl -u volleyball-monitor -n 10 --no-pager
systemctl show volleyball -p WatchdogTimestampMonotonic -p NRestarts
```

To reinstall the publisher on this VM after copying deploy/monitor.py and
deploy/volleyball-monitor.service to the existing deploy directory:

```bash
cd ~/volleyball
python3 -m venv .monitor
.monitor/bin/pip install oci==2.195.1
sudo install -m644 deploy/volleyball-monitor.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now volleyball-monitor
```
