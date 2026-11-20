# Data Sources, Limitations, and Scientific Methodology
## Air Quality Exposure Pattern Explorer

### 1. Data Sources

#### A. Air Quality Telemetry: OpenAQ Platform
- **Provider**: OpenAQ REST API (`https://api.openaq.org/v2`)
- **Scope**: Continuous Ambient Air Quality Monitoring Stations (CAAQMS) operated by state environmental boards (MPCB/CPCB) and IITM SAFAR in the Pune and Pimpri-Chinchwad municipal areas.
- **Pollutants**: PM2.5, PM10, NO2, SO2, CO, O3.
- **Reporting Frequency**: Hourly or sub-hourly telemetry.

#### B. Surface Meteorology: Open-Meteo Historical Archive & Forecast
- **Provider**: Open-Meteo API (`https://archive-api.open-meteo.com/v1/archive`)
- **Variables**: 2-meter air temperature, 2-meter relative humidity, 10-meter wind speed, 10-meter wind direction, surface barometric pressure, precipitation.
- **Temporal Resolution**: Hourly reanalysis and observational data.

---

### 2. Environmental Dynamics & Ingestion Limitations

1. **Correlation vs. Causation Advisory**:
   > **CRITICAL SCIENTIFIC PRINCIPLE:**
   > Statistical correlation between surface meteorological conditions (such as low wind speed or temperature) and elevated pollutant concentrations **does not establish direct causation**. 
   > Atmospheric dispersion involves non-linear turbulence, boundary-layer dynamics, planetary inversion heights, and complex photochemical kinetics (such as VOC-NOx-Ozone radical cycles). While calm winds correlate with stagnant particulate matter, the primary physical driver is lack of advective dispersion paired with active local emission sources.

2. **Spatial Representativeness & Representational Limits**:
   - Fixed-point monitoring stations represent a localized radius (neighborhood scale: 0.5–4 km). Topographical microclimates (such as the Katraj valley basin or riverside corridors) exhibit localized inversion trapping not captured by stations 10 km away.
   - Street canyon geometry in dense corridors (e.g. Shivajinagar) causes recirculation vortices that may report localized peaks that do not represent regional background exposure.

3. **Weather Integration Spatial & Temporal Matching Limits**:
   - Meteorological stations are paired with air quality monitors using a maximum spatial distance limit of **15 km** and temporal offset of **±30 minutes**.
   - Stations outside the 15 km threshold (such as Nigdi Pradhikaran when paired solely with central Pune weather sensors) are explicitly logged into `unmatched_records` with rejection reasons. In operational deployments, dedicated local automated weather stations (AWS) co-located at each air quality mast are recommended.

4. **Sensor Operational Challenges & Data Quality**:
   - Optical particle counters (OPCs) can overestimate fine particulate mass (PM2.5) during high relative humidity ($\text{RH} > 80\%$) due to the hygroscopic growth of aerosol particles.
   - Electrochemical gas sensors (NO2, SO2, CO) are subject to thermal drift and cross-sensitivity with other reducing/oxidizing gases.
   - Zero-point baseline drift and sensor flatlines are actively screened by the `STUCK_VALUE` gate (invariant values for $\ge 6$ consecutive hours).

---

### 3. Regulatory Standards vs Public Health Guidelines

The application strictly distinguishes statutory regulations from public health advisory targets:

| Pollutant | Indian NAAQS 24h Limit (Statutory) | WHO 2021 Guideline (Health Advisory) | Primary Health Concerns |
| :--- | :--- | :--- | :--- |
| **PM2.5** | $60\ \mu\text{g/m}^3$ | $15\ \mu\text{g/m}^3$ | Deep alveolar penetration, cardiovascular disease, systemic inflammation |
| **PM10** | $100\ \mu\text{g/m}^3$ | $45\ \mu\text{g/m}^3$ | Upper respiratory irritation, asthma exacerbation |
| **NO2** | $80\ \mu\text{g/m}^3$ | $25\ \mu\text{g/m}^3$ | Bronchial hyper-responsiveness, precursor to ozone and PM2.5 |
| **SO2** | $80\ \mu\text{g/m}^3$ | $40\ \mu\text{g/m}^3$ | Bronchoconstriction, acid aerosol formation |
| **CO** | $2.0\ \text{mg/m}^3$ (8h) | $4.0\ \text{mg/m}^3$ (24h) | Carboxyhemoglobin formation, hypoxia |
| **O3** | $100\ \mu\text{g/m}^3$ (8h) | $100\ \mu\text{g/m}^3$ (8h peak) | Reduced lung function, severe airway epithelial damage |
