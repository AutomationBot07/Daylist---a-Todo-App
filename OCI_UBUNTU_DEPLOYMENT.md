# Deploy Daylist on an Ubuntu VM in Oracle Cloud Infrastructure

This guide deploys Daylist on one Ubuntu 24.04 LTS Compute VM. Nginx accepts web traffic, HTTPS is provided by Let's Encrypt, and Uvicorn serves FastAPI on the VM's loopback interface. SQLite stores data in `todos.db` beside `main.py`.

## Before you begin

You need:

- An OCI account and permission to create a Compute instance and VCN networking rules.
- An SSH key pair. Keep the private key on your own computer; upload only the public key to OCI.
- The Daylist source code, available from a Git repository or ready to upload to the VM.
- A domain name pointed to the VM if you want a normal browser-trusted HTTPS certificate. You can test over the public IP before configuring a domain, but Let's Encrypt certificates require a domain name.

> **Access note:** Daylist has no login or user accounts. Anyone who can reach the site can add, complete, or delete tasks. Do not put private or sensitive information in it. Add authentication before sharing a public deployment with other users.

## 1. Create the OCI VM

In the OCI Console, create a Compute instance with an Ubuntu 24.04 image. Select a VCN and a **public subnet** with an Internet Gateway and route to it. Assign a public IPv4 address. Save the public IP and the private SSH key path for later. Oracle's [Linux instance connection guide](https://docs.oracle.com/en-us/iaas/Content/Compute/Tasks/connect-to-linux-instance.htm) lists `ubuntu` as the default username for Ubuntu images.

In the subnet's Security List, or preferably an attached Network Security Group, add stateful ingress rules:

| Source CIDR | Protocol | Destination port | Purpose |
| --- | --- | ---: | --- |
| Your public IP with `/32` | TCP | 22 | SSH administration |
| `0.0.0.0/0` | TCP | 80 | HTTP and certificate validation |
| `0.0.0.0/0` | TCP | 443 | HTTPS |

Restrict SSH to your own public IP when possible. Do not add an ingress rule for port `8000`; Nginx will proxy to Uvicorn locally. OCI's [security list documentation](https://docs.oracle.com/en-us/iaas/Content/Network/Concepts/securitylists.htm) explains subnet ingress rules and the [public subnet scenario](https://docs.oracle.com/en-us/iaas/Content/Network/Tasks/scenarioa.htm) shows the HTTP/HTTPS rule setup.

## 2. Connect and prepare Ubuntu

From your computer, replace the key path and IP, then connect:

```bash
ssh -i ~/.ssh/oci_daylist ubuntu@YOUR_VM_PUBLIC_IP
```

Update packages and install the tools needed to run the app and reverse proxy:

```bash
sudo apt update
sudo apt upgrade -y
sudo apt install -y git nginx python3-full python3-venv
```

Configure the host firewall as well as the OCI ingress rules. OCI's Ubuntu images can have a persistent `iptables` ruleset that rejects traffic before UFW's rules are considered, so `ufw allow` by itself may not open the port. Oracle documents this behavior in its [Ubuntu host firewall guide](https://blogs.oracle.com/developers/enabling-network-traffic-to-ubuntu-images-in-oracle-cloud-infrastructure). Inspect the input chain:

```bash
sudo iptables -L INPUT -n --line-numbers
```

On an OCI Ubuntu image, edit its persistent rules file:

```bash
sudo nano /etc/iptables/rules.v4
```

Keep the existing SSH accept rule for port `22`. Add the following two rules **before any catch-all `REJECT` rule** in the `INPUT` chain:

```text
-A INPUT -p tcp -m state --state NEW -m tcp --dport 80 -j ACCEPT
-A INPUT -p tcp -m state --state NEW -m tcp --dport 443 -j ACCEPT
```

Save the file, apply it, and confirm the accepts appear before `REJECT`:

```bash
sudo iptables-restore < /etc/iptables/rules.v4
sudo iptables -L INPUT -n --line-numbers
```

The OCI ingress rules and the host firewall must both allow the web ports. Do not expose port `8000`; Uvicorn should remain bound to `127.0.0.1` behind Nginx.

## 3. Put the app on the VM

Create a dedicated service account and application directory. The app directory must be writable by the service account because SQLite creates and updates `todos.db` there.

```bash
sudo useradd --system --user-group --create-home --home-dir /opt/daylist --shell /usr/sbin/nologin daylist
sudo mkdir -p /opt/daylist/app
sudo chown ubuntu:ubuntu /opt/daylist/app
```

Choose one way to copy the source:

**Clone a Git repository** (replace the URL with your repository):

```bash
git clone YOUR_REPOSITORY_URL /opt/daylist/app
```

**Or upload the project** from your computer with `scp` (run this command on your computer from the project directory):

```bash
ssh -i ~/.ssh/oci_daylist ubuntu@YOUR_VM_PUBLIC_IP 'mkdir -p /tmp/daylist-upload'
scp -i ~/.ssh/oci_daylist -r main.py requirements.txt templates static ubuntu@YOUR_VM_PUBLIC_IP:/tmp/daylist-upload/
```

Then, on the VM, copy the uploaded files into the app directory:

```bash
sudo cp -a /tmp/daylist-upload/. /opt/daylist/app/
```

Install the Python requirements in an isolated virtual environment and set ownership:

```bash
sudo python3 -m venv /opt/daylist/app/.venv
sudo /opt/daylist/app/.venv/bin/pip install --upgrade pip
sudo /opt/daylist/app/.venv/bin/pip install -r /opt/daylist/app/requirements.txt
sudo chown -R daylist:daylist /opt/daylist
```

If the source is a private repository, configure Git credentials or upload a source archive instead. Avoid putting repository tokens directly into shell history.

## 4. Run FastAPI with systemd

Create a systemd service file:

```bash
sudo nano /etc/systemd/system/daylist.service
```

Paste the following:

```ini
[Unit]
Description=Daylist FastAPI application
After=network.target

[Service]
User=daylist
Group=daylist
WorkingDirectory=/opt/daylist/app
Environment=PYTHONUNBUFFERED=1
ExecStart=/opt/daylist/app/.venv/bin/uvicorn main:app --host 127.0.0.1 --port 8000
Restart=on-failure
RestartSec=3

[Install]
WantedBy=multi-user.target
```

Enable and start the service:

```bash
sudo systemctl daemon-reload
sudo systemctl enable --now daylist
sudo systemctl status daylist
```

Uvicorn binds to `127.0.0.1`, so it is reachable by Nginx on the same VM but not directly from the internet. Check application logs with:

```bash
sudo journalctl -u daylist -n 100 --no-pager
```

## 5. Configure Nginx

If you have a domain, create an A record for it pointing to the VM public IP before continuing. Replace `todo.example.com` below with that domain. For IP-only testing, use `_` as `server_name` and skip the HTTPS section until you configure a domain.

Create an Nginx site:

```bash
sudo nano /etc/nginx/sites-available/daylist
```

Add this configuration, replacing the example domain:

```nginx
server {
    listen 80;
    listen [::]:80;
    server_name todo.example.com;

    location / {
        proxy_pass http://127.0.0.1:8000;
        proxy_http_version 1.1;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
    }
}
```

Enable the site, validate Nginx's configuration, and reload it:

```bash
sudo ln -s /etc/nginx/sites-available/daylist /etc/nginx/sites-enabled/daylist
sudo rm -f /etc/nginx/sites-enabled/default
sudo nginx -t
sudo systemctl reload nginx
```

Visit `http://todo.example.com` (or `http://YOUR_VM_PUBLIC_IP` for IP-only testing). If it does not load, check `sudo systemctl status daylist nginx`, the application journal, and the OCI ingress rules.

## 6. Enable HTTPS for a domain

The domain's A record must resolve to the VM's public IP, and ports 80 and 443 must be allowed in both OCI networking and UFW. Install Certbot using Ubuntu's current [TLS certificate guide](https://ubuntu.com/os/docs/latest/how-to/security/certificates/obtain-tls-certificates/):

```bash
sudo snap install --classic certbot
sudo ln -sf /snap/bin/certbot /usr/local/bin/certbot
```

Request a certificate and let Certbot configure Nginx. Include `www` only if its DNS record also points to this VM:

```bash
sudo certbot --nginx -d todo.example.com
```

Follow the prompt to redirect HTTP to HTTPS. Check renewal configuration with:

```bash
sudo certbot renew --dry-run
```

## 7. Verify the deployment and preserve data

- Open the HTTPS URL and add a test todo.
- Confirm that `sudo systemctl status daylist` reports the service as active.
- Confirm that the database exists at `/opt/daylist/app/todos.db` after the first app start.
- Back up `todos.db` regularly. For a simple manual backup, run `sudo cp /opt/daylist/app/todos.db /opt/daylist/todos-backup-$(date +%F).db`; store backups somewhere other than the same VM for disaster recovery.

When deploying code updates, copy or pull the new source into `/opt/daylist/app`, reinstall requirements if they changed, and restart the service:

```bash
sudo systemctl restart daylist
sudo systemctl status daylist
```

## Production notes

- The current template loads Tailwind with its browser Play CDN. Tailwind documents that the Play CDN is intended for development, not production. For a production deployment, build a static Tailwind stylesheet from the Jinja templates and link that generated file from `templates/index.html` instead of loading the browser script. See [Tailwind's Play CDN documentation](https://tailwindcss.com/docs/installation/play-cdn).
- The app uses a local SQLite file and has no authentication. This setup fits a small personal deployment. For multiple users or sensitive data, add authentication and access controls, and consider a managed database and a tested backup/restore process.
- The page also fetches Google Fonts and Tailwind resources from public CDNs, so visitors' browsers need internet access for those assets.

## Troubleshooting

| Symptom | Check |
| --- | --- |
| SSH times out | Public IP, route to Internet Gateway, OCI port 22 ingress from your IP, and `sudo iptables -L INPUT -n --line-numbers`; preserve the SSH accept rule before any `REJECT`. |
| Browser request times out and Nginx has no access log entry | Confirm the correct public IP, OCI ingress rules and subnet route, then inspect `sudo iptables -L INPUT -n --line-numbers`. On OCI Ubuntu, HTTP/HTTPS accepts must appear before any catch-all `REJECT`; apply persistent rules with `sudo iptables-restore < /etc/iptables/rules.v4`. |
| Nginx shows `502 Bad Gateway` | `sudo systemctl status daylist` and `sudo journalctl -u daylist -n 100 --no-pager`; confirm Uvicorn uses `127.0.0.1:8000`. |
| Tasks are not saved | Check that `/opt/daylist/app` is owned by `daylist` and writable, and inspect the service journal. |
| Certbot cannot validate the domain | Verify the domain A record matches the VM public IP and port 80 is reachable from the internet. |
