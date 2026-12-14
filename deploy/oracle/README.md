# Deploy to Oracle Cloud Always Free

Oracle's Always Free tier includes Ampere ARM servers with up to 4 cores and 24 GB of memory in total. That is enough to run the whole stack (PostgreSQL, Superset, Caddy and the nightly pipeline) at **no cost**, with a public read-only dashboard over HTTPS.

```
Internet ──HTTPS──► Oracle VM.Standard.A1.Flex (2 OCPU, 12 GB, Ubuntu 24.04 ARM)
                    ├─ Caddy: TLS (Let's Encrypt), <ip>.sslip.io
                    ├─ Superset 6.1: public read-only dashboard
                    ├─ PostgreSQL 17: the warehouse
                    └─ systemd timer 02:00 UTC: migrate → extract → dbt build
Secrets: generated on the server in /etc/dhis2-health/secrets.env (root only)
Deploys: deploy.sh copies the last commit over SSH and runs deploy/server/release.sh
```

The server-side files in [deploy/server](../server) are shared with the AWS deployment.

## 1. Create the account

1. Sign up at <https://signup.cloud.oracle.com/>. A card is needed for identity checks; Always Free resources are not charged.
2. **Choose the home region carefully: it can't be changed later.** Pick one near you with Ampere capacity. Johannesburg (`af-johannesburg-1`) is closest to East Africa; Frankfurt, Amsterdam, Paris and Marseille are good alternatives.

## 2. Create the server

Console → **Compute → Instances → Create instance**:

| Setting | Value |
|---|---|
| Name | `dhis2-health` |
| Image | **Canonical Ubuntu 24.04** (the aarch64 build is picked automatically for Ampere) |
| Shape | **Ampere → VM.Standard.A1.Flex**, **2 OCPU, 12 GB memory** (marked *Always Free-eligible*) |
| Networking | Create a new virtual cloud network with a **public subnet**, and **assign a public IPv4 address** |
| SSH keys | **Paste public key**: the contents of `~/.ssh/dhis2_oracle.pub` |
| Boot volume | 50 GB (Always Free covers up to 200 GB in total) |

Click **Create** and wait for **Running**. Copy the **public IP address**.

If you see **"Out of capacity"**, try another availability domain, try again later, or use 1 OCPU and 6 GB to start.

## 3. Open ports 80 and 443

Console → **Networking → Virtual cloud networks** → your VCN → **Security Lists** → *Default Security List* → **Add Ingress Rules**, twice:

| Source CIDR | IP protocol | Destination port |
|---|---|---|
| `0.0.0.0/0` | TCP | `80` |
| `0.0.0.0/0` | TCP | `443` |

(Port 22 for SSH is already open. The host firewall inside the server is opened by `prepare-host.sh`.)

## 4. Deploy

From the repository, after committing:

```bash
HOST=<public-ip> ./deploy/oracle/deploy.sh
```

The first run installs Docker and the tools, starts the stack, creates the database, runs the full pipeline and builds the dashboard. It takes about 10–15 minutes. It ends by printing the dashboard address, for example `https://129-151-10-20.sslip.io/superset/dashboard/dhis2-health/`.

Re-run the same command after each commit to deploy an update. The server keeps the last three releases in `/opt/dhis2/releases`. Data, Superset metadata and certificates live in Docker volumes and survive redeploys.

## Day to day

```bash
ssh -i ~/.ssh/dhis2_oracle ubuntu@<public-ip>
sudo cat /etc/dhis2-health/secrets.env              # Superset admin password and database passwords
systemctl list-timers dhis2-pipeline.timer          # next nightly run
journalctl -u dhis2-pipeline -n 100                 # last pipeline run
sudo docker ps                                      # running containers
```

## Things to know about Always Free

- **Idle reclamation.** Oracle may reclaim Always Free servers that stay idle for 7 days (CPU, network and memory all under 20%). Superset and PostgreSQL use about a quarter of 12 GB, which keeps memory above that line; that is why the guide uses 12 GB rather than 24 GB. Upgrading the account to *Pay As You Go* removes reclamation and capacity limits, and Always Free resources stay free. If you upgrade, set a budget alert.
- **The public IP** stays the same while the instance exists. To keep it even if you recreate the server, reserve a public IP under *Networking → IP Management*.
- **Backups.** Always Free includes 5 volume backups. You can schedule them under *Block Storage → Boot Volumes → Backup policies*.
- **Your own domain.** Point a DNS record at the public IP and deploy with `SITE_ADDRESS=dashboard.example.com HOST=<ip> ./deploy/oracle/deploy.sh`.
