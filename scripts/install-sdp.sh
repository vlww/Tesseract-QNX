#!/usr/bin/env bash
# Unattended install of the QNX Software Center and QNX SDP 8.0 on a headless
# Linux x86_64 host (cloud VM, CI box), following QNX's "Unattended installation
# on Linux" procedure. Requires a QNX license deployed to your myQNX account.
#
#   scripts/install-sdp.sh            # prompts for your myQNX email and password
#   QSC_INSTALLER=~/qnx-setup-2.0.4-202501021438-linux.run scripts/install-sdp.sh
#                                     # use an installer you already downloaded
#
# The password is only kept in this shell's memory; the myQNX session cookie is
# stored in ~/.qnx/myqnxcookies.auth, as the QNX procedure does.
set -euo pipefail

QSC_URL="${QSC_URL:-https://www.qnx.com/download/download/79441/qnx-setup-2.0.4-202501021438-linux.run}"
DEST="${QNX_SDP_DIR:-$HOME/qnx800}"
INST="${QSC_DIR:-$HOME/qnxinstall}"

if [ -z "${MYQNX_USER:-}" ]; then read -rp "myQNX email: " MYQNX_USER; fi
if [ -z "${MYQNX_PASSWORD:-}" ]; then read -rsp "myQNX password: " MYQNX_PASSWORD; echo; fi
AUTH=(-myqnx.user="$MYQNX_USER" -myqnx.password="$MYQNX_PASSWORD")

echo "==> logging in to myQNX"
mkdir -p ~/.qnx
curl -s --cookie-jar ~/.qnx/myqnxcookies.auth --form "userlogin=$MYQNX_USER" \
  --form "password=$MYQNX_PASSWORD" -X POST https://www.qnx.com/account/login.html >/dev/null

if [ ! -x "$INST/qnxsoftwarecenter/qnxsoftwarecenter_clt" ]; then
  if [ -n "${QSC_INSTALLER:-}" ]; then
    cp "$QSC_INSTALLER" /tmp/qnx-setup-lin.run      # installer you downloaded yourself
  else
    echo "==> downloading the QNX Software Center installer"
    curl -sSL --cookie ~/.qnx/myqnxcookies.auth "$QSC_URL" -o /tmp/qnx-setup-lin.run
  fi
  if head -c 1024 /tmp/qnx-setup-lin.run | grep -qi '<html'; then
    echo "error: got a web page instead of the installer: check your myQNX email/password" >&2
    exit 1
  fi
  chmod a+x /tmp/qnx-setup-lin.run
  echo "==> installing the QNX Software Center in $INST (accepts the QNX EULA)"
  /tmp/qnx-setup-lin.run force-override disable-auto-start agree-to-license-terms "$INST"
fi
CLT="$INST/qnxsoftwarecenter/qnxsoftwarecenter_clt"

echo "==> activating your license"
"$CLT" -syncLicenseKeys "${AUTH[@]}" -activateAll -listLicenseKeys

echo "==> installing QNX SDP 8.0 in $DEST (several GB, takes a while)"
"$CLT" -mirrorBaseline qnx800 "${AUTH[@]}"
"$CLT" -cleanInstall -destination "$DEST" -installBaseline com.qnx.qnx800 "${AUTH[@]}"

echo
echo "Done. Set up the environment with:"
echo "  source $DEST/qnxsdp-env.sh && qcc -V"
