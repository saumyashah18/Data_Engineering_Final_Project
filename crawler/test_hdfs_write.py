import os
from hdfs import InsecureClient

ip = os.environ["MASTER_IP"]
client = InsecureClient(f"http://{ip}:9870", user=os.environ.get("HDFS_USER", "hadoop"))
client.makedirs("/data/raw/_test")
client.write("/data/raw/_test/hello.txt", data=b"hello from a crawler machine\n", overwrite=True)
print(client.content("/data/raw/_test/hello.txt"))
print("OK - write works from this machine")