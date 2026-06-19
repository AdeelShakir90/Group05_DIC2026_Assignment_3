import json
import os
import boto3
import nltk
from nltk.sentiment import SentimentIntensityAnalyzer
# Ensure NLTK finds the included data regardless of execution environment
nltk.data.path.append(os.path.join(os.path.dirname(__file__), 'nltk_data'))
endpoint = None
if os.environ.get("STAGE") == "local":
    endpoint = "http://localhost:4566"

dynamodb = boto3.resource("dynamodb", endpoint_url=endpoint)
ssm = boto3.client("ssm", endpoint_url=endpoint)

sia = SentimentIntensityAnalyzer()

def get_param(name):
    return ssm.get_parameter(Name=name)["Parameter"]["Value"]

def handler(event, context):
    table_name = get_param("/dic/reviews/table")
    table = dynamodb.Table(table_name)

    for record in event["Records"]:
        if record["eventName"] != "INSERT":
            continue
        new_image = record["dynamodb"]["NewImage"]
        item = {k: list(v.values())[0] for k, v in new_image.items()}
        review_id = item["reviewId"]
        text = item.get("originalText", "") + " " + item.get("originalSummary", "")

        scores = sia.polarity_scores(text)
        compound = scores["compound"]
        if compound >= 0.05:
            label = "positive"
        elif compound <= -0.05:
            label = "negative"
        else:
            label = "neutral"

        table.update_item(
            Key={"reviewId": review_id},
            UpdateExpression="SET sentiment_label = :l, sentiment_compound = :c, #st = :s",
            ExpressionAttributeNames={"#st": "status"},
            ExpressionAttributeValues={
                ":l": label,
                ":c": str(compound),
                ":s": "COMPLETE"
            }
        )

    return {"statusCode": 200}