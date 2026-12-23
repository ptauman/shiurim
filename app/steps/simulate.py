"""Simulation mode: shows what would happen, without sending or uploading anything."""

import time


def run(context):
    params = context.params
    for percent in (0, 35, 70, 100):
        context.report(percent, 'הדמיה')
        time.sleep(0.6)
    if context.step['action'] == 'email':
        return 'הדמיה · מייל התוצאה לא נשלח באמת'
    if context.step['action'] == 'whatsapp':
        return f'הדמיה · היה נשלח לקבוצה {params["group"]}'
    if context.step['action'] == 'drive':
        return f'הדמיה · היה נשמר בשם "{params["name"]}"'
    return f'הדמיה · {context.step["label"]}'
