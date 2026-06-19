import os
import json
import time
import uuid
import boto3
import pytest

os.environ["AWS_DEFAULT_REGION"] = "us-east-1"
os.environ["AWS_ACCESS_KEY_ID"] = "test"
os.environ["AWS_SECRET_ACCESS_KEY"] = "test"

ENDPOINT = "http://localhost:4566"

s3 = boto3.client("s3", endpoint_url=ENDPOINT)
dynamodb = boto3.resource("dynamodb", endpoint_url=ENDPOINT)
ssm = boto3.client("ssm", endpoint_url=ENDPOINT)
lamb = boto3.client("lambda", endpoint_url=ENDPOINT)

bucket = ssm.get_parameter(Name="/dic/reviews/bucket")["Parameter"]["Value"]
reviews_table = dynamodb.Table(ssm.get_parameter(Name="/dic/reviews/table")["Parameter"]["Value"])
customers_table = dynamodb.Table(ssm.get_parameter(Name="/dic/customers/table")["Parameter"]["Value"])

@pytest.fixture(autouse=True)
def wait_for_lambdas():
    for f in ["preprocess", "profanity-check", "sentiment-analysis"]:
        lamb.get_waiter("function_active").wait(FunctionName=f)

def upload_review(review_dict, key=None):
    if key is None:
        key = f"test_{uuid.uuid4().hex}.json"
    s3.put_object(Bucket=bucket, Key=key, Body=json.dumps(review_dict).encode("utf-8"))
    return key

def get_item(key):
    for _ in range(20):
        resp = reviews_table.get_item(Key={"reviewId": key})
        if "Item" in resp and resp["Item"].get("status") == "COMPLETE":
            return resp["Item"]
        time.sleep(1)
    raise TimeoutError("Item not processed in time")

def test_clean_review():
    key = upload_review({"reviewerID": "user1", "reviewText": "I love this product", "summary": "Great"})
    item = get_item(key)
    assert item["profanity_pass"] == True
    assert "sentiment_label" in item

def test_profanity_review():
    key = upload_review({"reviewerID": "user2", "reviewText": "This is damn bad", "summary": "awful"})
    item = get_item(key)
    assert item["profanity_pass"] == False
    # Check customer counter
    cust = customers_table.get_item(Key={"reviewerID": "user2"})["Item"]
    assert cust["impolite_count"] >= 1

def test_banning():
    reviewer = "user_ban"
    for i in range(4):
        upload_review({"reviewerID": reviewer, "reviewText": "damn shit", "summary": "terrible"})
        time.sleep(2)   # let processing occur
    cust = customers_table.get_item(Key={"reviewerID": reviewer})["Item"]
    assert cust["banned"] == True
    assert cust["impolite_count"] >= 4

def test_sentiment_positive():
    key = upload_review({"reviewerID": "user3", "reviewText": "Absolutely fantastic product", "summary": "wonderful"})
    item = get_item(key)
    assert item["sentiment_label"] == "positive"

def test_sentiment_negative():
    key = upload_review({"reviewerID": "user4", "reviewText": "Horrible product, waste of money", "summary": "terrible"})
    item = get_item(key)
    assert item["sentiment_label"] == "negative"