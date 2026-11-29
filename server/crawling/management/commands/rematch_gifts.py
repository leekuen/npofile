from crawling.management.commands.rematch_pending import Command as RematchPending


class Command(RematchPending):
    help = "舊名稱，同 rematch_pending（LK-63 起裁罰也一起重新比對）。"
