# Research questions

Each question uses the template below. Questions are added by the user only.

## Template

### Q#. <the question, in one sentence>
- **Guiding reason:**
- **What an answer looks like:**
- **Relevant data:**
- **How to test it:**
- **Possible issues:**

---

Q1. How calibrated are ATP tennis matches on Kalshi?
- Guiding reason: If a player is priced at x% to win a match, do such matches end up with such players winning x% of the time? Essentially, are favorites less favorite than we think, or are matches at 51-49 closer to 60-40? If there are discrepancies in the calibration, they can be exploited for profit on the prediction markets

- What an answer looks like: An answer would look like a graph, with implied initial odds on the x-axis and wins / total from such odds on the y-axis (see issues section).

- Relevant data: Kalshi price data, specifically the price at starting time; this will necessarily lead to symmetry across p and 1-p probabilities, as the 40% player winning is the same as the 60% player losing.

- How to test it: If there is a statistically significant margin between the 95% confidence interval of chance to win given an initial probability p and the actual probability p.

- Possible issues: An issue might be that since there are essentially 99 value for the probabilities to take on (1-99), we won't have as smooth a graph, because without incrementing, we'd be left with some implied odds with lots of data and some without much data. 

Q2: How calibrateed are ITF/WTF matches on Kalshi?
- This is essentially the same as Q1, except for the following
    - As opposed to ATP matches, ITF and WTF matches settle at 50-50 during cancellation. This leads to significantly less calibration in a variety of directions.
        - Longshots might have final prices and therefore "half-wins" much higher than their initial price, making them attractive
        - On the other hand, if the market has priced this in already, then the favorite might be underpriced, leading to more consistent wins.
        - Either way, the market lends itself to inefficiency.
        - An extension of this will be using feeds from ITF/WTF matches and seeing if match cancellation can be predicted.
            - This will require much more work, as video data will need to be analysed to create signal towards cancellation prediction.
        - In addition, we could simplify this by buying players who are both underdogs and have played a lot recently, or who have shown signs of fatigue in recent matches


Q3: 


