import os, pickle, subprocess, requests
def run(host, blob, session_key, logger):
    requests.get("https://api.example.com/x", verify=False)
    requests.get("http://api.example.com/y")
    subprocess.run("ping -c 1 " + host, shell=True)
    os.system("rm -rf /tmp/x " + host)
    logger.info("key=%s", session_key)
    return pickle.loads(blob), eval(host)
