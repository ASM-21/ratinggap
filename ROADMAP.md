# Roadmap

What would make the result stronger, in rough order of value.

1. **Real hourly years, not typical years.** Run the same analysis on 20 or more actual years of
   NOAA ISD hourly observations per station (`weather.load_isd_csv` already reads them), so
   extremes and instrument changes are represented instead of averaged away. Solar would come from
   a satellite irradiance product.
2. **More stations.** A national sweep of first-order ASOS stations would show where the
   ambient-adjusted rating is most often too high and whether coastal sites behave like Miami.
3. **Conductor-height wind.** Replace the x0.7 and x1.3 brackets with a log-law or terrain-class
   correction from 10 m to conductor height.
4. **Published line-sensor data.** Any public dynamic-line-rating field data set would let the
   modelled conductor temperature be checked against a measured one.
5. **Creep history in the sag model.** Track the permanent aluminium strain from the year's
   temperature history instead of fixing it.
6. **Transformer load from public metering.** Replace the synthetic residential shape with public
   feeder or smart-meter load profiles where they exist.
7. **Real EV and heat pump interval data for Track 9.** Replace the synthetic sessions and heat pump
   model with public charging-session and metered heat pump data, and rerun the design-day
   comparison on saturationpoint's feeder population directly.
