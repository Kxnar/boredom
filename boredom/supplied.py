"""User-supplied starting boards, indexed by Pacific puzzle date."""

BOARDS = {
    "2026-12-15": {
        "binary": {
            "rows": ("000000", "000000", "021120", "020010", "011210", "000000"),
            "links": {(8, 9): False},
        },
        "trails": {
            "rows": ("B·E·H", "LAZRC", "TO·ET", "CRMBA", "H·E·M"),
            "paths": (
                (0, 5, 6, 7, 2),
                (10, 11, 16, 15, 20),
                (22, 17, 18, 13, 8),
                (24, 19, 14, 9, 4),
            ),
        },
        "ladder": {
            "rungs": (
                (
                    "SLIM",
                    "The top + bottom rows = Two words that can describe someone who is thin.",
                ),
                ("SLAM", "Shut, but certainly not gently"),
                ("SEAM", "Line on a garment"),
                ("SEAR", "Char to seal in the juices"),
                ("BEAR", '"It\'s more than I can ___!" (overwhelmed phrase)'),
                ("BEAN", 'Word following "coffee" or "kidney"'),
                (
                    "LEAN",
                    "The top + bottom rows = Two words that can describe someone who is thin.",
                ),
            ),
            "order": (5, 2, 4, 1, 3),
        },
    }
}
