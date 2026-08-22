# MovieFlix --- AI-Powered Movie Recommendation System

A full-stack movie recommendation application that combines **machine
learning, NLP, FastAPI, Streamlit, and the TMDB API** to deliver
personalized movie recommendations through a modern, Netflix-inspired
interface.

The recommendation engine uses **TF-IDF vectorization and cosine
similarity** to identify movies with similar textual characteristics.
The application also uses TMDB to enrich the experience with movie
posters, backdrops, metadata, and discovery categories.

------------------------------------------------------------------------

## Project Overview

MovieFlix is designed to solve a simple problem:

> **Given a movie a user likes, how can we recommend other movies that
> are similar?**

The system processes movie metadata and transforms textual information
into numerical representations using **TF-IDF**. It then calculates
similarity between movies using **cosine similarity** and returns the
most relevant recommendations.

The application is exposed through a **FastAPI backend** and presented
through a **Streamlit frontend**.

### Core Recommendation Flow

``` text
User selects/searches a movie
          │
          ▼
     Streamlit UI
          │
          ▼
      FastAPI API
          │
          ▼
   Movie lookup/index
          │
          ▼
      TF-IDF matrix
          │
          ▼
   Cosine similarity
          │
          ▼
   Similarity ranking
          │
          ▼
 Recommended movies
          │
          ▼
 TMDB posters / metadata
```

------------------------------------------------------------------------

## Live Demo

**Live Application:**  
https://movie-recommendation-1-9vw6.onrender.com

The deployed application provides the complete movie recommendation experience through the browser.

---

## Features

### Recommendation Engine

-   Content-based movie recommendation
-   TF-IDF-based text representation
-   Cosine similarity for movie matching
-   Precomputed recommendation assets for faster inference
-   Movie title lookup through an indexed mapping

### Movie Discovery

-   Trending movies
-   Popular movies
-   Top-rated movies
-   Now-playing movies
-   Upcoming movies
-   Genre-based recommendations

### Movie Experience

-   Netflix-inspired dark interface
-   Featured movie hero section
-   Movie poster grids
-   Movie details view
-   Backdrop images
-   Movie overview and metadata
-   Search/discovery interface

### Backend

-   FastAPI REST API
-   Pydantic-based request/response validation
-   CORS middleware
-   Environment-variable configuration
-   TMDB API integration

### Deployment

-   GitHub-based source control
-   Streamlit frontend
-   FastAPI backend
-   Production deployment support
-   Environment variables for API credentials

------------------------------------------------------------------------

## Machine Learning Approach

MovieFlix uses a **content-based filtering** approach.

Instead of depending on ratings from other users, the system recommends
movies based on the textual/content similarity between movies.

### 1. Movie Metadata

The project works with movie metadata containing fields such as:

-   Title
-   Overview
-   Genres
-   Original language
-   Release date
-   Popularity
-   Vote average
-   Vote count
-   Poster path
-   Backdrop information

The primary dataset used during development is:

``` text
movies_metadata.csv
```

### 2. Text Representation

Relevant movie text is converted into numerical features using:

**TF-IDF --- Term Frequency-Inverse Document Frequency**

TF-IDF gives greater importance to words that are useful for
distinguishing one movie from another.

Conceptually:

``` text
Movie metadata
      ↓
Text preprocessing
      ↓
TF-IDF Vectorization
      ↓
Numerical movie vectors
```

### 3. Similarity Calculation

For a selected movie, the system compares its TF-IDF vector with other
movie vectors using **cosine similarity**.

``` text
Similarity(A, B) =
       A · B
    ───────────
     ||A|| ||B||
```

A higher cosine similarity means the movies have more similar textual
content.

### 4. Recommendation

The similarity scores are ranked in descending order, and the
highest-scoring movies are returned as recommendations.

------------------------------------------------------------------------

## Technology Stack

  Layer                    Technology
  ------------------------ ---------------------------------------
  Programming Language     Python
  Machine Learning         Scikit-learn
  NLP                      TF-IDF
  Similarity               Cosine Similarity
  Data Processing          Pandas, NumPy
  Backend                  FastAPI
  API Server               Uvicorn
  Frontend                 Streamlit
  External API             TMDB
  HTTP Client              HTTPX
  Validation               Pydantic
  Environment Management   python-dotenv
  Serialization            Pickle
  Version Control          Git + GitHub
  Deployment               Render / Streamlit-compatible hosting

------------------------------------------------------------------------

## Project Structure

``` text
Movie-Recommendation/
│
├── app.py                    # Streamlit frontend
├── main.py                   # FastAPI backend
│
├── mov_pred_sys.ipynb        # Model development / experimentation
│
├── movies_metadata.csv       # Movie metadata dataset
│
├── df.pkl                    # Processed movie dataframe
├── indices.pkl               # Movie title → dataframe index mapping
├── tfidf.pkl                 # Fitted TF-IDF vectorizer
├── tfidf_matrix.pkl          # TF-IDF feature matrix
│
├── requirements.txt          # Python dependencies
├── .env                      # Local environment variables
├── .gitignore                # Git exclusions
└── README.md                 # Project documentation
```

> **Security:** `.env` should never be committed to GitHub. API keys
> must be stored as environment variables.

------------------------------------------------------------------------

## Local Setup

### 1. Clone the repository

``` bash
git clone https://github.com/sahilrawat1415-cell/Movie-Recommendation.git
cd Movie-Recommendation
```

### 2. Create a virtual environment

Windows:

``` powershell
python -m venv .venv
```

Activate it:

``` powershell
.\.venv\Scripts\Activate.ps1
```

macOS / Linux:

``` bash
python3 -m venv .venv
source .venv/bin/activate
```

### 3. Install dependencies

``` bash
pip install -r requirements.txt
```

### 4. Configure environment variables

Create a `.env` file in the project root:

``` env
TMDB_API_KEY=your_tmdb_api_key
```

Do not expose your real API key in the repository.

### 5. Start the FastAPI backend

``` bash
uvicorn main:app --reload
```

The API will normally be available at:

``` text
http://127.0.0.1:8000
```

FastAPI's interactive documentation is available at:

``` text
http://127.0.0.1:8000/docs
```

### 6. Start the Streamlit frontend

Open another terminal, activate the same virtual environment, and run:

``` bash
streamlit run app.py
```

The Streamlit application will normally open at:

``` text
http://localhost:8501
```

------------------------------------------------------------------------

## Environment Variables

The application uses environment variables for credentials and
configuration.

  Variable         Purpose
  ---------------- --------------------------------------
  `TMDB_API_KEY`   Authentication for TMDB API requests

Example:

``` env
TMDB_API_KEY=xxxxxxxxxxxxxxxx
```

For production deployment, configure this through the hosting provider's
environment-variable settings rather than committing `.env`.

------------------------------------------------------------------------

## API Architecture

The project separates the user interface from the recommendation/backend
logic.

``` text
                ┌───────────────────┐
                │     Streamlit     │
                │     Frontend      │
                └─────────┬─────────┘
                          │
                       HTTP API
                          │
                          ▼
                ┌───────────────────┐
                │      FastAPI      │
                │      Backend      │
                └─────────┬─────────┘
                          │
              ┌───────────┼───────────┐
              │           │           │
              ▼           ▼           ▼
           Pickle      TF-IDF       TMDB
           Assets      Engine        API
```

This separation makes the project easier to maintain and provides a path
toward replacing the Streamlit frontend with a dedicated web frontend in
the future.

------------------------------------------------------------------------

## Deployment

The project can be deployed using a GitHub-connected hosting workflow.

### Streamlit Frontend

Use the Streamlit application entry point:

``` text
app.py
```

### FastAPI Backend

Use:

``` bash
uvicorn main:app --host 0.0.0.0 --port $PORT
```

For a Render-style deployment, the frontend start command can be:

``` bash
streamlit run app.py --server.address 0.0.0.0 --server.port $PORT
```

The backend and frontend should be configured with the appropriate
environment variables and service URLs.

------------------------------------------------------------------------

## Why Content-Based Filtering?

A content-based recommender is a strong starting point for this project
because it does not require a large user-rating matrix.

For example:

``` text
User likes:
The Dark Knight

System analyzes:
- Overview
- Genres
- Keywords / textual metadata

System finds:
Movies with similar content

Result:
Recommended movies
```

### Advantages

-   Does not require user history
-   Easy to explain
-   Works for new movies if metadata is available
-   Relatively lightweight
-   Good demonstration of NLP + ML concepts

### Limitations

-   Recommendations depend heavily on metadata quality
-   Can recommend movies that are too similar
-   Does not understand individual user taste deeply
-   Does not solve the cold-start problem for users as well as a
    personalized collaborative system could
-   TF-IDF does not understand semantic meaning as deeply as modern
    embedding models

------------------------------------------------------------------------

## Model Assets

The trained/precomputed assets are stored using Python pickle
serialization.

### `tfidf.pkl`

Contains the fitted TF-IDF vectorizer.

### `tfidf_matrix.pkl`

Contains the numerical TF-IDF representation of the movie corpus.

### `indices.pkl`

Maps movie titles to their corresponding dataframe indices.

### `df.pkl`

Contains the processed movie dataframe required by the recommendation
system.

These files allow the application to load the trained/precomputed
components instead of rebuilding the TF-IDF representation every time
the application starts.

------------------------------------------------------------------------

## Example Recommendation

``` text
Input:
Toy Story

        ↓

TF-IDF representation

        ↓

Cosine similarity

        ↓

Similarity ranking

        ↓

Top similar movies
```

The final results are then displayed through the MovieFlix interface.

------------------------------------------------------------------------

## Challenges Solved During Development

This project involved more than training a model. The development
process also covered practical engineering problems such as:

-   Preparing and processing movie metadata
-   Building a content-based recommendation pipeline
-   Persisting model artifacts
-   Connecting a machine learning component to an API
-   Connecting the API to a frontend
-   Integrating an external movie API
-   Handling API credentials securely
-   Managing Python virtual environments
-   Managing dependencies through `requirements.txt`
-   Debugging package/version issues
-   Deploying the application
-   Connecting the project to GitHub
-   Designing a production-style user interface

------------------------------------------------------------------------

## Future Improvements

The current system is content-based. Several improvements could make it
significantly more advanced.

### Recommendation Improvements

-   Movie embeddings using Sentence Transformers
-   Semantic similarity instead of only TF-IDF
-   Collaborative filtering
-   Hybrid recommendation system
-   User profiles and recommendation history
-   Personalized ranking
-   Genre and actor preference learning

### Engineering Improvements

-   PostgreSQL / MongoDB for persistent movie data
-   Redis caching
-   Docker containerization
-   Automated testing
-   CI/CD pipeline
-   API rate limiting
-   Structured logging
-   Monitoring and error tracking

### Product Improvements

-   User authentication
-   Watchlist
-   Ratings
-   "Because you watched..." recommendations
-   Trailer integration
-   Personalized home page
-   Infinite scrolling
-   Better search
-   Mobile-responsive frontend

### Advanced ML Direction

A future version could use:

``` text
TF-IDF
   +
Semantic Embeddings
   +
Collaborative Filtering
   +
User Preferences
   ↓
Hybrid Recommendation Engine
```

This would move the project from a basic content-based recommender
toward a more production-oriented recommendation system.

------------------------------------------------------------------------

## Learning Outcomes

This project demonstrates practical experience with:

-   Python
-   Pandas and NumPy
-   Natural Language Processing
-   TF-IDF
-   Cosine similarity
-   Scikit-learn
-   Machine learning model persistence
-   REST APIs
-   FastAPI
-   Streamlit
-   External API integration
-   Environment variables
-   Git and GitHub
-   Application deployment
-   Debugging and dependency management

------------------------------------------------------------------------

## Disclaimer

Movie information, posters, and related metadata are provided through
**The Movie Database (TMDB)** API.

This project is an educational and portfolio project and is not
affiliated with or endorsed by Netflix or TMDB.

------------------------------------------------------------------------

## Author

**Sahil Rawat**

GitHub:\
https://github.com/sahilrawat1415-cell

Project Repository:\
https://github.com/sahilrawat1415-cell/Movie-Recommendation

------------------------------------------------------------------------

## License

This project is intended primarily for educational and portfolio
purposes.

If you plan to distribute or commercialize the application, review the
licensing and usage requirements of the dataset, TMDB API, and all
third-party dependencies.
