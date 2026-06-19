import json
import os
import boto3
from profanityfilter import ProfanityFilter

endpoint = None
if os.environ.get("STAGE") == "local":
    endpoint = "http://localhost:4566"

dynamodb = boto3.resource("dynamodb", endpoint_url=endpoint)
ssm = boto3.client("ssm", endpoint_url=endpoint)

pf = ProfanityFilter()

def get_param(name):
    return ssm.get_parameter(Name=name)["Parameter"]["Value"]

def get_bad_words(text):
    """
    Detect which words in `text` are treated as profanity by ProfanityFilter.
    Returns a list of bad words.
    """
    censored = pf.censor(text)
    orig_words = text.split()
    censored_words = censored.split()
    bad = []
    for ow, cw in zip(orig_words, censored_words):
        # A censored word becomes exactly '****' (or a string of asterisks)
        if cw != ow and set(cw) == {'*'}:
            bad.append(ow)
    return bad

def handler(event, context):
    reviews_table_name = get_param("/dic/reviews/table")
    customers_table_name = get_param("/dic/customers/table")
    reviews_table = dynamodb.Table(reviews_table_name)
    customers_table = dynamodb.Table(customers_table_name)

    for record in event.get("Records", []):
        if record.get("eventName") != "INSERT":
            continue
        new_image = record["dynamodb"]["NewImage"]
        # Convert DynamoDB JSON to plain dict
        item = {k: list(v.values())[0] for k, v in new_image.items()}
        review_id = item["reviewId"]
        reviewer_id = item["reviewerID"]
        tokens = json.loads(item.get("preprocessedTokens", "[]"))

        text = " ".join(tokens)
        is_clean = pf.is_clean(text)
        bad_words = get_bad_words(text) if not is_clean else []

        # Update Reviews table
        reviews_table.update_item(
            Key={"reviewId": review_id},
            UpdateExpression="SET profanity_pass = :p, bad_words_found = :b",
            ExpressionAttributeValues={":p": is_clean, ":b": json.dumps(bad_words)}
        )

        if not is_clean:
            # atomic increment using ADD
            customers_table.update_item(
                Key={"reviewerID": reviewer_id},
                UpdateExpression="ADD impolite_count :inc",
                ExpressionAttributeValues={":inc": 1}
            )
            # check if count > 3 and set banned
            resp = customers_table.get_item(Key={"reviewerID": reviewer_id})
            count = resp.get("Item", {}).get("impolite_count", 0)
            if count > 3:
                customers_table.update_item(
                    Key={"reviewerID": reviewer_id},
                    UpdateExpression="SET banned = :b",
                    ExpressionAttributeValues={":b": True}
                )

    return {"statusCode": 200}