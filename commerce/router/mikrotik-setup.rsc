# PRUDEN NETWORK - MikroTik (RouterOS 7) starter script.
# Run AFTER the basic hotspot is created (IP > Hotspot > Hotspot Setup on the Wi-Fi bridge).
# Replace 192.168.88.10 with the PRUDEN server's address and choose a strong API password.

# Let unpaid customers open the shop page (the "walled garden") without internet:
/ip hotspot walled-garden ip add dst-address=192.168.88.10 action=accept comment="PRUDEN shop"

# Speed profile shared by vouchers (change 2M/2M to the speed you sell):
/ip hotspot user profile set [find name=default] rate-limit="2M/2M" shared-users=1

# A limited user the PRUDEN server uses to create Wi-Fi codes through the REST API:
/user group add name=pruden-api policy=read,write,api,rest-api
/user add name=pruden-api group=pruden-api password="CHANGE-ME-STRONG-PASSWORD"
/ip service set www disabled=no
