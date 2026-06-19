import os
import json
import time
import boto3

AWS_ENDPOINT = os.environ.get("MINISTACK_ENDPOINT", "http://localhost:4566")
s3 = boto3.client("s3", endpoint_url=AWS_ENDPOINT)
dynamodb = boto3.resource("dynamodb", endpoint_url=AWS_ENDPOINT)
ssm = boto3.client("ssm", endpoint_url=AWS_ENDPOINT)

bucket = ssm.get_parameter(Name="/dic/reviews/bucket")["Parameter"]["Value"]
reviews_table = dynamodb.Table(ssm.get_parameter(Name="/dic/reviews/table")["Parameter"]["Value"])
customers_table = dynamodb.Table(ssm.get_parameter(Name="/dic/customers/table")["Parameter"]["Value"])

devset_path = "../data/reviews_devset.json"   # adjust

# Upload each review as an individual object
with open(devset_path, "r", encoding="utf-8") as f:
    for i, line in enumerate(f):
        review = json.loads(line)
        key = f"review_{i:06d}.json"
        s3.put_object(Bucket=bucket, Key=key, Body=json.dumps(review).encode("utf-8"))

print(f"Uploaded {i+1} reviews. Waiting for processing...")

# Wait until all items have status COMPLETE
expected = i + 1
while True:
    response = reviews_table.scan(
        FilterExpression="#st = :s",
        ExpressionAttributeNames={"#st": "status"},
        ExpressionAttributeValues={":s": "COMPLETE"}
    )
    completed = len(response.get("Items", []))
    print(f"{completed}/{expected} completed")
    if completed >= expected:
        break
    time.sleep(2)

# Compute statistics
all_items = reviews_table.scan()["Items"]
pos = sum(1 for it in all_items if it.get("sentiment_label") == "positive")
neg = sum(1 for it in all_items if it.get("sentiment_label") == "negative")
neu = sum(1 for it in all_items if it.get("sentiment_label") == "neutral")
profanity_fail = sum(1 for it in all_items if it.get("profanity_pass") == False)

banned_users = []
cust_response = customers_table.scan(
    FilterExpression="banned = :b",
    ExpressionAttributeValues={":b": True}
)
for item in cust_response.get("Items", []):
    banned_users.append(item["reviewerID"])

print(f"Positive: {pos}")
print(f"Neutral:  {neu}")
print(f"Negative: {neg}")
print(f"Did not pass profanity check: {profanity_fail}")
print(f"Banned users: {banned_users}")

# Optionally write to a file
with open("results.txt", "w") as out:
    out.write(f"Positive reviews: {pos}\nNeutral reviews: {neu}\nNegative reviews: {neg}\n")
    out.write(f"Reviews failing profanity: {profanity_fail}\n")
    out.write(f"Banned users: {', '.join(banned_users) if banned_users else 'None'}\n")