import yaml
import configparser
import os
import subprocess

with open('/boot/firmware/bee.yml', 'r') as yml:
    ymlconfig = yaml.safe_load(yml)

nwconfig = configparser.ConfigParser()
nwconfig.optionxform = str

sections = {
    'connection': {
        'id': ymlconfig['Wifi']['AP'],
        'type': 'wifi',
        'interface-name': 'wlan0'
    },
    'wifi': {
        'mode': 'infrastructure',
        'ssid': ymlconfig['Wifi']['AP']
    },
    'wifi-security': {
        'auth-alg': 'open',
        'key-mgmt': 'wpa-psk',
        'psk': ymlconfig['Wifi']['PW']
    },
    'ipv4': {'method': 'auto'},
    'ipv6': {'method': 'auto', 'addr-gen-mode': 'stable-privacy'}
}

for section, options in sections.items():
    if not nwconfig.has_section(section):
        nwconfig.add_section(section)
    for key, value in options.items():
        nwconfig[section][key] = value

temp_file = "/tmp/preconfigured.nmconnection"
with open(temp_file, "w", encoding="utf-8") as configfile:
    nwconfig.write(configfile, space_around_delimiters=False)

os.chmod(temp_file, 0o600)
target_path = "/etc/NetworkManager/system-connections/preconfigured.nmconnection"

try:
    subprocess.run(["sudo", "mv", temp_file, target_path], check=True)
    subprocess.run(["sudo", "chown", "root:root", target_path], check=True)
    subprocess.run(["sudo", "nmcli", "connection", "reload"], check=True)
    print(f"Successfully deployed to {target_path}")
except subprocess.CalledProcessError as e:
    print(f"Error during deployment: {e}")
