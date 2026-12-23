# SPEC — Numbers read as they are typed

| | |
|---|---|
| **Version** | 1.0 |
| **Source** | Hestia AI proactive (found while solving the GitHub notes) |
| **Status** | Done |

## 1. Today (verified in code)
- Workout log: «squat 82,5x8» becomes 82 repetitions and 5 kg x 8.
- Telegram fields: «350.000» becomes 350, «1.250,50» is refused.
- Wardrobe and self-care prices: «1.250» becomes 1.25, «1.250,50» is refused.

## 2. Rules
- `hestia_common.typed_numbers.typed_number(text)` is the one reader of a typed number: a dot followed by exactly three digits
  separates the thousands, any other single dot or comma is the decimal one.
- Workout log: a comma stuck between two numbers is the decimal one when the second is the weight of a set («82,5x8», one or two
  decimals); with a space, after the repetitions of a set or between plain repetitions («8,7,6») it goes to the next set.
- The effort («@8,5») takes the comma only for the half point.

## 3. Acceptance
- «82,5x8» = 82.5 kg x 8; «80x8,82,5x7,85x6» = three sets; «8,7,6» = three sets of repetitions only.
- «350.000 €», «1.250,50», «82,5» read right in Telegram, wardrobe and self-care.

## 4. Not changed
Numbers that arrive from the model or from another program (dot = decimal) and the amounts of the expenses, already read right.
