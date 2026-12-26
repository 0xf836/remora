# Linux client: WireGuard over Remora with existing credentials

This guide is for Linux with systemd and `wg-quick`, and an already configured
Remora and WireGuard server. Remora supports Linux GNU x86_64 with kernel 6.1+
and its release binary requires glibc 2.36+. Run these commands on the client.
The examples use a new interface named `wg-remora`. Back up any existing VPN
profile before changing it, and do not manage the same interface with both
NetworkManager and `wg-quick`.

```text
Applications → WireGuard → 127.0.0.1:51821 → Remora client
              → QUIC/UDP → Remora server → server-side WireGuard
```

## 1. Obtain these items from the administrator

| Item | Purpose |
| --- | --- |
| Existing client WireGuard profile | Client `PrivateKey`, `Address`, server `PublicKey`, `AllowedIPs`, and optionally `PresharedKey` and DNS |
| Remora address, e.g. `https://remora.example.com` | TLS name and QUIC/UDP port, 443 by default |
| `client.token` | Existing token authorized by the Remora server |
| `ca.pem` | Trusted CA certificate or PEM bundle used to verify Remora's certificate |
| Authorized `target`, e.g. `127.0.0.1:51820` | WireGuard UDP endpoint as seen from the Remora server |
| Remora/WireGuard size profile | Standard profile: 1452/1400 bytes and WG MTU 1280 |

A WireGuard key does not replace the Remora token. The administrator must
provide a token and authorize the exact `target` on the server. This guide does
not generate keys or tokens. The token is 64 lowercase hexadecimal ASCII
characters, optionally followed by LF; use the provided file without
re-encoding it or adding whitespace. Do not publish the profile, token, or
output from `wg showconf` / `wg show … dump`.

## 2. Install the software

Install the packages for your distribution:

```bash
# Debian / Ubuntu
sudo apt update
sudo apt install wireguard-tools iproute2 ca-certificates curl

# Fedora
sudo dnf install wireguard-tools iproute ca-certificates curl

# Arch Linux
sudo pacman -S --needed wireguard-tools iproute2 ca-certificates curl
```

See the [official WireGuard installation page](https://www.wireguard.com/install/).
Check that the kernel module and tools are available:

```bash
sudo modprobe wireguard
wg --version
ip -Version
```

Download a compatible Remora release from [Releases](https://github.com/0xf836/remora/releases):
the `remora-vVERSION-x86_64-unknown-linux-gnu.tar.gz` archive and its
`SHA256SUMS`. Replace `VERSION` with the selected release. From a dedicated
download directory:

```bash
sha256sum --check SHA256SUMS
# Continue only after the checksum for the selected archive passes.
tar -xzf remora-vVERSION-x86_64-unknown-linux-gnu.tar.gz
./remora --version
sudo install -m 0755 remora /usr/local/bin/remora
```

The checksum verifies integrity; obtain the files from a trusted project
release. Alternatively, see [building from source](build.md).

## 3. Install the provided files and configure Remora

Create a dedicated system user with a stable UID. Skip user creation if it
already exists:

```bash
sudo useradd --system --user-group --no-create-home --shell /usr/sbin/nologin remora-client
sudo install -d -o remora-client -g remora-client -m 0700 /etc/remora-client
```

From the directory containing the provided `client.token` and `ca.pem`:

```bash
sudo install -o remora-client -g remora-client -m 0600 client.token /etc/remora-client/client.token
sudo install -o remora-client -g remora-client -m 0600 ca.pem /etc/remora-client/ca.pem
sudo install -o remora-client -g remora-client -m 0600 /dev/null /etc/remora-client/client.toml
sudoedit /etc/remora-client/client.toml
```

These install commands are for a new configuration. Repeating them overwrites
the files, including `client.toml`. Set its contents to:

```toml
schema_version = 1

[client]
listen = "127.0.0.1:51821"
proxy = "https://remora.example.com"
target = "127.0.0.1:51820"
ca_file = "ca.pem"
token_file = "client.token"
# Optionally pin the IP address and port provided by the administrator:
# connect_address = "203.0.113.10:443"

[diagnostics]
level = "info"
format = "text"
snapshots = false
```

Replace `proxy` and `target` with the provided values. `target` is not the VPN
client address or the public proxy address; it is the UDP service on the
server's loopback interface in this example. The port in `proxy` must match the
externally reachable UDP port. `connect_address` pins the transport IP while
preserving TLS name verification from `proxy`; this can help when proxy DNS
depends on the VPN being up. The IP in the comment is only an example. See
[proxy name and connection address](configuration.md#proxy-name-and-connection-address).

CA and token paths are relative to the TOML file's directory. Use regular
files: Remora rejects symlinks in every path component and unsafe permissions
on secrets. Here the token is owned by `remora-client` with mode `0600`; Remora
does not need to run as root.

```bash
sudo -u remora-client /usr/local/bin/remora check-config --config /etc/remora-client/client.toml
```

Configuration validation does not use the network. It does not confirm server
reachability, authorization for `target`, or WireGuard operation.

## 4. Create the Remora systemd service

Create `/etc/systemd/system/remora-client.service` with `sudoedit`:

```ini
[Unit]
Description=Remora client for WireGuard
Wants=network-online.target
After=network-online.target

[Service]
Type=simple
User=remora-client
Group=remora-client
ExecStartPre=/usr/local/bin/remora check-config --config /etc/remora-client/client.toml
ExecStart=/usr/local/bin/remora client --config /etc/remora-client/client.toml
NoNewPrivileges=true
CapabilityBoundingSet=
Restart=on-failure
RestartSec=2s
TimeoutStopSec=5s

[Install]
WantedBy=multi-user.target
```

Verify the unit and start the service:

```bash
sudo systemd-analyze verify /etc/systemd/system/remora-client.service
sudo systemctl daemon-reload
sudo systemctl enable --now remora-client.service
sudo systemctl status remora-client.service --no-pager
sudo journalctl -u remora-client.service -n 30 --no-pager
sudo ss -lunp 'sport = :51821'
```

The local UDP listener should bind to `127.0.0.1:51821`. A full UDP session to
`target` is established when application traffic arrives; seeing no accepted
tunnel before starting WireGuard is not by itself an error.

## 5. Configure WireGuard and keep Remora outside the VPN route

Install the provided profile under a new name:

```bash
sudo install -d -m 0700 /etc/wireguard
sudo install -o root -g root -m 0600 client-wg.conf /etc/wireguard/wg-remora.conf
id -u remora-client
ip -4 rule show
ip -6 rule show
sudoedit /etc/wireguard/wg-remora.conf
```

Keep the provided `PrivateKey`, `Address`, `PublicKey`, `PresharedKey` (if
present), `AllowedIPs`, and agreed DNS settings. Change or add:

```ini
[Interface]
# Keep the other provided Interface settings in this section.
MTU = 1280
PreUp = ip -4 rule add priority 100 uidrange REMORA_UID-REMORA_UID lookup main
PreUp = ip -6 rule add priority 100 uidrange REMORA_UID-REMORA_UID lookup main
PostDown = ip -4 rule del priority 100 uidrange REMORA_UID-REMORA_UID lookup main
PostDown = ip -6 rule del priority 100 uidrange REMORA_UID-REMORA_UID lookup main

[Peer]
# Keep the other provided Peer settings in this section.
Endpoint = 127.0.0.1:51821
PersistentKeepalive = 25
```

This is a fragment to edit into the existing profile, not a complete file. Do
not add a second `Interface` section or duplicate the server `Peer`. Replace
**every** `REMORA_UID` with the number from `id -u remora-client`. Priority 100
must be free and precede the VPN rules in both address families. If it is
occupied, choose another free priority after local rule 0 and before the VPN
rules. If IPv6 is disabled in the kernel, omit both `ip -6` lines.

These rules route traffic from the dedicated Remora user through the ordinary
`main` table, including its default route. They are needed for a full tunnel
with `AllowedIPs = 0.0.0.0/0` and/or `::/0`; otherwise Remora's own QUIC traffic
can enter WireGuard and create a routing loop. They also apply to split tunnels
when the route to the proxy in `main` uses the ordinary network. Do not run
other applications that need VPN access as this user. The rules are added
before the interface is configured and removed when it is shut down. If
`wg-quick up` fails after adding a rule, inspect `ip rule show` and remove any
leftover rules with the exact `PostDown` commands before trying again.

Use the standard automatic `wg-quick` routing (`Table` unset or `auto`). For
`Table = off`, `/1` routes, multiple VPNs, or custom firewall/kill-switch hooks,
agree on the rules separately: the UID exception does not bypass firewall
denials or more specific VPN routes in `main`. See
[WireGuard routing](https://www.wireguard.com/netns/) and the
[wg-quick implementation](https://git.zx2c4.com/wireguard-tools/tree/src/wg-quick/linux.bash).

`MTU = 1280` is a suitable starting point for Remora's standard 1452/1400
profile. For other agreed sizes, use the [MTU table](wireguard.md#choosing-a-size-profile).
Do not change the server profile based on this client guide.
`PersistentKeepalive = 25` keeps WireGuard active independently of the QUIC
keepalive.

### DNS and IPv6

The `DNS` field in `wg-quick` requires a compatible `resolvconf` command. If
the profile uses it, install the appropriate package for your distribution or
configure the provided DNS with your resolver manager. Do not remove `DNS`
just to make startup succeed; first ensure name resolution works after
connection. A local DNS stub and its upstream may use separate routes; check
where DNS queries actually go.

An IPv4 default route does not redirect IPv6. A full dual-stack VPN requires a
provided IPv6 address, `::/0` in `AllowedIPs`, and IPv6 support on the server.
With an IPv4-only profile, available IPv6 may go directly to the network; agree
on disabling or blocking it according to your machine's policy. This guide
does not install a kill switch or guarantee that bypass traffic is blocked.

## 6. Start and verify

Set the startup order with `sudo systemctl edit wg-quick@wg-remora.service`,
then add:

```ini
[Unit]
Wants=remora-client.service
After=remora-client.service
```

`After` orders processes but does not check network readiness. WireGuard
retries its handshake, and Remora reconnects after temporary failures.

```bash
sudo systemctl daemon-reload
sudo systemctl start wg-quick@wg-remora.service
sudo systemctl status wg-quick@wg-remora.service --no-pager
sudo wg show wg-remora latest-handshakes
sudo wg show wg-remora transfer
ip -4 rule show
ip -6 rule show
```

Generate traffic to the provided **inner** server address, for example:

```bash
ping -c 3 <WG_SERVER_IPV4>
ping -c 3 -M do -s 1252 <WG_SERVER_IPV4>
```

Replace the placeholder with the actual address, without angle brackets. The
second test sends a 1280-byte IPv4 packet and requires ICMP to be allowed. Also
check the reverse direction from the server and the applications you need. A
fresh handshake and a small ping do not confirm full-size packet delivery in
both directions.

If you use a pinned IPv4 proxy, check its transport route:

```bash
ip -4 route get <PROXY_IPV4> uid <REMORA_UID>
```

It should use the ordinary external interface, not `wg-remora`. For IPv6, use
`ip -6 route get`. If the proxy uses a DNS name, check every address Remora may
select. `main` must have a working route to the outside network. For a full
tunnel, also check the public address through a trusted service and verify DNS
and IPv6 behavior. After successful verification, enable WireGuard at boot:

```bash
sudo systemctl enable wg-quick@wg-remora.service
```

## 7. Troubleshooting and shutdown

- **Private-file permission error:** check token ownership, mode `0600`, access
  by user `remora-client` to the directory, and that no path component is a symlink.
- **TLS error:** check the system clock, `proxy`, and that the provided CA
  matches the server certificate. Changing `connect_address` does not change
  the name being verified.
- **No QUIC connection:** check DNS and reachability of Remora's UDP port;
  HTTPS over TCP on the same port does not confirm QUIC access.
- **Session rejected:** ask the administrator to check the token and
  authorization for the exact `target`; server credential changes require a
  Remora restart.
- **Worked until WireGuard started:** check the UID exceptions, route to the
  proxy, and firewall. QUIC going through `wg-remora` may indicate a routing loop.
- **Handshake succeeds but data stalls:** check both WireGuard peer MTUs, both
  Remora size profiles, routes, DNS, and server forwarding/NAT for a full tunnel.

Client logs: `sudo journalctl -u remora-client.service -n 50 --no-pager`.
See [troubleshooting](troubleshooting.md). Remove addresses and other sensitive
details before sharing output; do not attach secret files.

To disable the connection and startup:

```bash
sudo systemctl disable --now wg-quick@wg-remora.service
sudo systemctl disable --now remora-client.service
```

WireGuard is stopped first, then Remora. On successful shutdown, `wg-quick`
removes its routes and the UID rules from `PostDown`. Saved keys and
configuration are not deleted.
