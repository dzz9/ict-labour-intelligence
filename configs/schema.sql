--
-- PostgreSQL database dump
--

\restrict I3czleWtCZS2cN79wgFrfWg4EWT9U9D7pzBouhturBRbAv1oHw2hnwQ1qlV6knG

-- Dumped from database version 18.7
-- Dumped by pg_dump version 18.1

-- Started on 2026-12-04 18:15:21

SET statement_timeout = 0;
SET lock_timeout = 0;
SET idle_in_transaction_session_timeout = 0;
SET transaction_timeout = 0;
SET client_encoding = 'UTF8';
SET standard_conforming_strings = on;
SELECT pg_catalog.set_config('search_path', '', false);
SET check_function_bodies = false;
SET xmloption = content;
SET client_min_messages = warning;
SET row_security = off;

SET default_tablespace = '';

SET default_table_access_method = heap;

--
-- TOC entry 233 (class 1259 OID 17152)
-- Name: companies; Type: TABLE; Schema: public; Owner: postgres
--

CREATE TABLE public.companies (
    company_id integer NOT NULL,
    company_name character varying(200) NOT NULL
);
ALTER TABLE ONLY public.companies ALTER COLUMN company_id SET (pg_attver=52293648);
ALTER TABLE ONLY public.companies ALTER COLUMN company_name SET (pg_attver=52293648);


ALTER TABLE public.companies OWNER TO postgres;

--
-- TOC entry 232 (class 1259 OID 17151)
-- Name: companies_company_id_seq; Type: SEQUENCE; Schema: public; Owner: postgres
--

CREATE SEQUENCE public.companies_company_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


ALTER SEQUENCE public.companies_company_id_seq OWNER TO postgres;

--
-- TOC entry 5092 (class 0 OID 0)
-- Dependencies: 232
-- Name: companies_company_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: postgres
--

ALTER SEQUENCE public.companies_company_id_seq OWNED BY public.companies.company_id;


--
-- TOC entry 234 (class 1259 OID 17171)
-- Name: curriculum_skills; Type: TABLE; Schema: public; Owner: postgres
--

CREATE TABLE public.curriculum_skills (
    skill_id integer NOT NULL,
    programme_name character varying(80) NOT NULL,
    covered boolean DEFAULT false NOT NULL,
    last_reviewed date
);
ALTER TABLE ONLY public.curriculum_skills ALTER COLUMN skill_id SET (pg_attver=53336608);
ALTER TABLE ONLY public.curriculum_skills ALTER COLUMN programme_name SET (pg_attver=53336608);
ALTER TABLE ONLY public.curriculum_skills ALTER COLUMN covered SET (pg_attver=53336608);
ALTER TABLE ONLY public.curriculum_skills ALTER COLUMN last_reviewed SET (pg_attver=53336608);


ALTER TABLE public.curriculum_skills OWNER TO postgres;

--
-- TOC entry 224 (class 1259 OID 17015)
-- Name: locations; Type: TABLE; Schema: public; Owner: postgres
--

CREATE TABLE public.locations (
    location_id integer NOT NULL,
    city character varying(60) NOT NULL,
    state character varying(60) NOT NULL
);
ALTER TABLE ONLY public.locations ALTER COLUMN location_id SET (pg_attver=50256936);
ALTER TABLE ONLY public.locations ALTER COLUMN city SET (pg_attver=50256936);
ALTER TABLE ONLY public.locations ALTER COLUMN state SET (pg_attver=50256936);


ALTER TABLE public.locations OWNER TO postgres;

--
-- TOC entry 223 (class 1259 OID 17014)
-- Name: locations_location_id_seq; Type: SEQUENCE; Schema: public; Owner: postgres
--

CREATE SEQUENCE public.locations_location_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


ALTER SEQUENCE public.locations_location_id_seq OWNER TO postgres;

--
-- TOC entry 5093 (class 0 OID 0)
-- Dependencies: 223
-- Name: locations_location_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: postgres
--

ALTER SEQUENCE public.locations_location_id_seq OWNED BY public.locations.location_id;


--
-- TOC entry 231 (class 1259 OID 17078)
-- Name: posting_skills; Type: TABLE; Schema: public; Owner: postgres
--

CREATE TABLE public.posting_skills (
    posting_id integer NOT NULL,
    skill_id integer NOT NULL,
    confidence_score numeric(5,4),
    extraction_method character varying(20),
    CONSTRAINT chk_confidence_score CHECK (((confidence_score IS NULL) OR ((confidence_score >= (0)::numeric) AND (confidence_score <= (1)::numeric))))
);
ALTER TABLE ONLY public.posting_skills ALTER COLUMN posting_id SET (pg_attver=50493808);
ALTER TABLE ONLY public.posting_skills ALTER COLUMN skill_id SET (pg_attver=50493808);
ALTER TABLE ONLY public.posting_skills ALTER COLUMN confidence_score SET (pg_attver=50493808);
ALTER TABLE ONLY public.posting_skills ALTER COLUMN extraction_method SET (pg_attver=50493808);


ALTER TABLE public.posting_skills OWNER TO postgres;

--
-- TOC entry 230 (class 1259 OID 17049)
-- Name: postings_fact; Type: TABLE; Schema: public; Owner: postgres
--

CREATE TABLE public.postings_fact (
    posting_id integer NOT NULL,
    raw_posting_id integer NOT NULL,
    role_category_id integer,
    location_id integer,
    job_title character varying(200) NOT NULL,
    seniority_level character varying(30),
    employment_type character varying(30),
    salary_min numeric(12,2),
    salary_max numeric(12,2),
    posted_date date,
    collected_date date DEFAULT CURRENT_DATE NOT NULL,
    is_active boolean DEFAULT true NOT NULL,
    company_id integer,
    CONSTRAINT chk_salary_range CHECK (((salary_max IS NULL) OR (salary_min IS NULL) OR (salary_max >= salary_min)))
);
ALTER TABLE ONLY public.postings_fact ALTER COLUMN posting_id SET (pg_attver=50420088);
ALTER TABLE ONLY public.postings_fact ALTER COLUMN raw_posting_id SET (pg_attver=50420088);
ALTER TABLE ONLY public.postings_fact ALTER COLUMN role_category_id SET (pg_attver=50420088);
ALTER TABLE ONLY public.postings_fact ALTER COLUMN location_id SET (pg_attver=50420088);
ALTER TABLE ONLY public.postings_fact ALTER COLUMN job_title SET (pg_attver=50420088);
ALTER TABLE ONLY public.postings_fact ALTER COLUMN seniority_level SET (pg_attver=50420088);
ALTER TABLE ONLY public.postings_fact ALTER COLUMN employment_type SET (pg_attver=50420088);
ALTER TABLE ONLY public.postings_fact ALTER COLUMN salary_min SET (pg_attver=50420088);
ALTER TABLE ONLY public.postings_fact ALTER COLUMN salary_max SET (pg_attver=50420088);
ALTER TABLE ONLY public.postings_fact ALTER COLUMN posted_date SET (pg_attver=50420088);
ALTER TABLE ONLY public.postings_fact ALTER COLUMN collected_date SET (pg_attver=50420088);
ALTER TABLE ONLY public.postings_fact ALTER COLUMN is_active SET (pg_attver=50420088);
ALTER TABLE ONLY public.postings_fact ALTER COLUMN company_id SET (pg_attver=52375208);


ALTER TABLE public.postings_fact OWNER TO postgres;

--
-- TOC entry 229 (class 1259 OID 17048)
-- Name: postings_fact_posting_id_seq; Type: SEQUENCE; Schema: public; Owner: postgres
--

CREATE SEQUENCE public.postings_fact_posting_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


ALTER SEQUENCE public.postings_fact_posting_id_seq OWNER TO postgres;

--
-- TOC entry 5094 (class 0 OID 0)
-- Dependencies: 229
-- Name: postings_fact_posting_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: postgres
--

ALTER SEQUENCE public.postings_fact_posting_id_seq OWNED BY public.postings_fact.posting_id;


--
-- TOC entry 222 (class 1259 OID 16391)
-- Name: raw_postings; Type: TABLE; Schema: public; Owner: postgres
--

CREATE TABLE public.raw_postings (
    raw_posting_id integer NOT NULL,
    source character varying(30) NOT NULL,
    source_posting_id character varying(120) NOT NULL,
    url text NOT NULL,
    scraped_at timestamp with time zone DEFAULT now() NOT NULL,
    raw_json jsonb NOT NULL,
    processed boolean NOT NULL
);
ALTER TABLE ONLY public.raw_postings ALTER COLUMN raw_posting_id SET (pg_attver=30522984);
ALTER TABLE ONLY public.raw_postings ALTER COLUMN source SET (pg_attver=30522984);
ALTER TABLE ONLY public.raw_postings ALTER COLUMN source_posting_id SET (pg_attver=30522984);
ALTER TABLE ONLY public.raw_postings ALTER COLUMN url SET (pg_attver=30522984);
ALTER TABLE ONLY public.raw_postings ALTER COLUMN scraped_at SET (pg_attver=30522984);
ALTER TABLE ONLY public.raw_postings ALTER COLUMN raw_json SET (pg_attver=30522984);
ALTER TABLE ONLY public.raw_postings ALTER COLUMN processed SET (pg_attver=30522984);


ALTER TABLE public.raw_postings OWNER TO postgres;

--
-- TOC entry 221 (class 1259 OID 16390)
-- Name: raw_postings_raw_posting_id_seq; Type: SEQUENCE; Schema: public; Owner: postgres
--

CREATE SEQUENCE public.raw_postings_raw_posting_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


ALTER SEQUENCE public.raw_postings_raw_posting_id_seq OWNER TO postgres;

--
-- TOC entry 5095 (class 0 OID 0)
-- Dependencies: 221
-- Name: raw_postings_raw_posting_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: postgres
--

ALTER SEQUENCE public.raw_postings_raw_posting_id_seq OWNED BY public.raw_postings.raw_posting_id;


--
-- TOC entry 226 (class 1259 OID 17027)
-- Name: role_categories; Type: TABLE; Schema: public; Owner: postgres
--

CREATE TABLE public.role_categories (
    role_category_id integer NOT NULL,
    role_category_name character varying(60) NOT NULL
);
ALTER TABLE ONLY public.role_categories ALTER COLUMN role_category_id SET (pg_attver=50360064);
ALTER TABLE ONLY public.role_categories ALTER COLUMN role_category_name SET (pg_attver=50360064);


ALTER TABLE public.role_categories OWNER TO postgres;

--
-- TOC entry 225 (class 1259 OID 17026)
-- Name: role_categories_role_category_id_seq; Type: SEQUENCE; Schema: public; Owner: postgres
--

CREATE SEQUENCE public.role_categories_role_category_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


ALTER SEQUENCE public.role_categories_role_category_id_seq OWNER TO postgres;

--
-- TOC entry 5096 (class 0 OID 0)
-- Dependencies: 225
-- Name: role_categories_role_category_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: postgres
--

ALTER SEQUENCE public.role_categories_role_category_id_seq OWNED BY public.role_categories.role_category_id;


--
-- TOC entry 228 (class 1259 OID 17038)
-- Name: skills; Type: TABLE; Schema: public; Owner: postgres
--

CREATE TABLE public.skills (
    skill_id integer NOT NULL,
    skill_name character varying(100) NOT NULL,
    skill_category character varying(50),
    taxonomy_code character varying(30)
);
ALTER TABLE ONLY public.skills ALTER COLUMN skill_id SET (pg_attver=50402920);
ALTER TABLE ONLY public.skills ALTER COLUMN skill_name SET (pg_attver=50402920);
ALTER TABLE ONLY public.skills ALTER COLUMN skill_category SET (pg_attver=50402920);
ALTER TABLE ONLY public.skills ALTER COLUMN taxonomy_code SET (pg_attver=50402920);


ALTER TABLE public.skills OWNER TO postgres;

--
-- TOC entry 227 (class 1259 OID 17037)
-- Name: skills_skill_id_seq; Type: SEQUENCE; Schema: public; Owner: postgres
--

CREATE SEQUENCE public.skills_skill_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


ALTER SEQUENCE public.skills_skill_id_seq OWNER TO postgres;

--
-- TOC entry 5097 (class 0 OID 0)
-- Dependencies: 227
-- Name: skills_skill_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: postgres
--

ALTER SEQUENCE public.skills_skill_id_seq OWNED BY public.skills.skill_id;


--
-- TOC entry 4899 (class 2604 OID 17155)
-- Name: companies company_id; Type: DEFAULT; Schema: public; Owner: postgres
--

ALTER TABLE ONLY public.companies ALTER COLUMN company_id SET DEFAULT nextval('public.companies_company_id_seq'::regclass);


--
-- TOC entry 4893 (class 2604 OID 17018)
-- Name: locations location_id; Type: DEFAULT; Schema: public; Owner: postgres
--

ALTER TABLE ONLY public.locations ALTER COLUMN location_id SET DEFAULT nextval('public.locations_location_id_seq'::regclass);


--
-- TOC entry 4896 (class 2604 OID 17052)
-- Name: postings_fact posting_id; Type: DEFAULT; Schema: public; Owner: postgres
--

ALTER TABLE ONLY public.postings_fact ALTER COLUMN posting_id SET DEFAULT nextval('public.postings_fact_posting_id_seq'::regclass);


--
-- TOC entry 4891 (class 2604 OID 16394)
-- Name: raw_postings raw_posting_id; Type: DEFAULT; Schema: public; Owner: postgres
--

ALTER TABLE ONLY public.raw_postings ALTER COLUMN raw_posting_id SET DEFAULT nextval('public.raw_postings_raw_posting_id_seq'::regclass);


--
-- TOC entry 4894 (class 2604 OID 17030)
-- Name: role_categories role_category_id; Type: DEFAULT; Schema: public; Owner: postgres
--

ALTER TABLE ONLY public.role_categories ALTER COLUMN role_category_id SET DEFAULT nextval('public.role_categories_role_category_id_seq'::regclass);


--
-- TOC entry 4895 (class 2604 OID 17041)
-- Name: skills skill_id; Type: DEFAULT; Schema: public; Owner: postgres
--

ALTER TABLE ONLY public.skills ALTER COLUMN skill_id SET DEFAULT nextval('public.skills_skill_id_seq'::regclass);


--
-- TOC entry 4927 (class 2606 OID 17161)
-- Name: companies companies_company_name_key; Type: CONSTRAINT; Schema: public; Owner: postgres
--

ALTER TABLE ONLY public.companies
    ADD CONSTRAINT companies_company_name_key UNIQUE (company_name);


--
-- TOC entry 4929 (class 2606 OID 17159)
-- Name: companies companies_pkey; Type: CONSTRAINT; Schema: public; Owner: postgres
--

ALTER TABLE ONLY public.companies
    ADD CONSTRAINT companies_pkey PRIMARY KEY (company_id);


--
-- TOC entry 4931 (class 2606 OID 17179)
-- Name: curriculum_skills curriculum_skills_pkey; Type: CONSTRAINT; Schema: public; Owner: postgres
--

ALTER TABLE ONLY public.curriculum_skills
    ADD CONSTRAINT curriculum_skills_pkey PRIMARY KEY (skill_id, programme_name);


--
-- TOC entry 4906 (class 2606 OID 17025)
-- Name: locations locations_city_state_key; Type: CONSTRAINT; Schema: public; Owner: postgres
--

ALTER TABLE ONLY public.locations
    ADD CONSTRAINT locations_city_state_key UNIQUE (city, state);


--
-- TOC entry 4908 (class 2606 OID 17023)
-- Name: locations locations_pkey; Type: CONSTRAINT; Schema: public; Owner: postgres
--

ALTER TABLE ONLY public.locations
    ADD CONSTRAINT locations_pkey PRIMARY KEY (location_id);


--
-- TOC entry 4925 (class 2606 OID 17085)
-- Name: posting_skills posting_skills_pkey; Type: CONSTRAINT; Schema: public; Owner: postgres
--

ALTER TABLE ONLY public.posting_skills
    ADD CONSTRAINT posting_skills_pkey PRIMARY KEY (posting_id, skill_id);


--
-- TOC entry 4922 (class 2606 OID 17062)
-- Name: postings_fact postings_fact_pkey; Type: CONSTRAINT; Schema: public; Owner: postgres
--

ALTER TABLE ONLY public.postings_fact
    ADD CONSTRAINT postings_fact_pkey PRIMARY KEY (posting_id);


--
-- TOC entry 4904 (class 2606 OID 16405)
-- Name: raw_postings raw_postings_pkey; Type: CONSTRAINT; Schema: public; Owner: postgres
--

ALTER TABLE ONLY public.raw_postings
    ADD CONSTRAINT raw_postings_pkey PRIMARY KEY (raw_posting_id);


--
-- TOC entry 4910 (class 2606 OID 17034)
-- Name: role_categories role_categories_pkey; Type: CONSTRAINT; Schema: public; Owner: postgres
--

ALTER TABLE ONLY public.role_categories
    ADD CONSTRAINT role_categories_pkey PRIMARY KEY (role_category_id);


--
-- TOC entry 4912 (class 2606 OID 17036)
-- Name: role_categories role_categories_role_category_name_key; Type: CONSTRAINT; Schema: public; Owner: postgres
--

ALTER TABLE ONLY public.role_categories
    ADD CONSTRAINT role_categories_role_category_name_key UNIQUE (role_category_name);


--
-- TOC entry 4914 (class 2606 OID 17045)
-- Name: skills skills_pkey; Type: CONSTRAINT; Schema: public; Owner: postgres
--

ALTER TABLE ONLY public.skills
    ADD CONSTRAINT skills_pkey PRIMARY KEY (skill_id);


--
-- TOC entry 4916 (class 2606 OID 17047)
-- Name: skills skills_skill_name_key; Type: CONSTRAINT; Schema: public; Owner: postgres
--

ALTER TABLE ONLY public.skills
    ADD CONSTRAINT skills_skill_name_key UNIQUE (skill_name);


--
-- TOC entry 4932 (class 1259 OID 17185)
-- Name: idx_curriculum_skills_programme; Type: INDEX; Schema: public; Owner: postgres
--

CREATE INDEX idx_curriculum_skills_programme ON public.curriculum_skills USING btree (programme_name);


--
-- TOC entry 4923 (class 1259 OID 17099)
-- Name: idx_posting_skills_skill_id; Type: INDEX; Schema: public; Owner: postgres
--

CREATE INDEX idx_posting_skills_skill_id ON public.posting_skills USING btree (skill_id);


--
-- TOC entry 4917 (class 1259 OID 17167)
-- Name: idx_postings_fact_company; Type: INDEX; Schema: public; Owner: postgres
--

CREATE INDEX idx_postings_fact_company ON public.postings_fact USING btree (company_id);


--
-- TOC entry 4918 (class 1259 OID 17097)
-- Name: idx_postings_fact_location; Type: INDEX; Schema: public; Owner: postgres
--

CREATE INDEX idx_postings_fact_location ON public.postings_fact USING btree (location_id);


--
-- TOC entry 4919 (class 1259 OID 17098)
-- Name: idx_postings_fact_posted_date; Type: INDEX; Schema: public; Owner: postgres
--

CREATE INDEX idx_postings_fact_posted_date ON public.postings_fact USING btree (posted_date);


--
-- TOC entry 4920 (class 1259 OID 17096)
-- Name: idx_postings_fact_role_category; Type: INDEX; Schema: public; Owner: postgres
--

CREATE INDEX idx_postings_fact_role_category ON public.postings_fact USING btree (role_category_id);


--
-- TOC entry 4939 (class 2606 OID 17180)
-- Name: curriculum_skills curriculum_skills_skill_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: postgres
--

ALTER TABLE ONLY public.curriculum_skills
    ADD CONSTRAINT curriculum_skills_skill_id_fkey FOREIGN KEY (skill_id) REFERENCES public.skills(skill_id) ON DELETE CASCADE;


--
-- TOC entry 4937 (class 2606 OID 17086)
-- Name: posting_skills posting_skills_posting_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: postgres
--

ALTER TABLE ONLY public.posting_skills
    ADD CONSTRAINT posting_skills_posting_id_fkey FOREIGN KEY (posting_id) REFERENCES public.postings_fact(posting_id) ON DELETE CASCADE;


--
-- TOC entry 4938 (class 2606 OID 17091)
-- Name: posting_skills posting_skills_skill_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: postgres
--

ALTER TABLE ONLY public.posting_skills
    ADD CONSTRAINT posting_skills_skill_id_fkey FOREIGN KEY (skill_id) REFERENCES public.skills(skill_id) ON DELETE CASCADE;


--
-- TOC entry 4933 (class 2606 OID 17162)
-- Name: postings_fact postings_fact_company_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: postgres
--

ALTER TABLE ONLY public.postings_fact
    ADD CONSTRAINT postings_fact_company_id_fkey FOREIGN KEY (company_id) REFERENCES public.companies(company_id);


--
-- TOC entry 4934 (class 2606 OID 17073)
-- Name: postings_fact postings_fact_location_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: postgres
--

ALTER TABLE ONLY public.postings_fact
    ADD CONSTRAINT postings_fact_location_id_fkey FOREIGN KEY (location_id) REFERENCES public.locations(location_id);


--
-- TOC entry 4935 (class 2606 OID 17063)
-- Name: postings_fact postings_fact_raw_posting_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: postgres
--

ALTER TABLE ONLY public.postings_fact
    ADD CONSTRAINT postings_fact_raw_posting_id_fkey FOREIGN KEY (raw_posting_id) REFERENCES public.raw_postings(raw_posting_id);


--
-- TOC entry 4936 (class 2606 OID 17068)
-- Name: postings_fact postings_fact_role_category_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: postgres
--

ALTER TABLE ONLY public.postings_fact
    ADD CONSTRAINT postings_fact_role_category_id_fkey FOREIGN KEY (role_category_id) REFERENCES public.role_categories(role_category_id);


-- Completed on 2026-12-04 18:15:22

--
-- PostgreSQL database dump complete
--

\unrestrict I3czleWtCZS2cN79wgFrfWg4EWT9U9D7pzBouhturBRbAv1oHw2hnwQ1qlV6knG

