"""Public clinic information for the GP booking pilot."""

import re
from copy import deepcopy
from math import asin, cos, radians, sin, sqrt
from typing import Any, Literal
from urllib.parse import urlparse

from agent.geocoding import BROADWAY, geocode_suburb, gp_entries
from agent.postcode_gp_directory import lookup_nearby, lookup_postcode


BUPA_DIRECTORY = "https://www.bupa.com.au/find-a-provider/oshc"

MELBOURNE_CLINICS = (
    {
        "name": "University of Melbourne Health Service",
        "area": "Parkville VIC",
        "student_eligibility": "This entry covers current University of Melbourne students.",
        "direct_billing": "published_with_conditions",
        "billing_details": (
            "Current University of Melbourne students with valid Bupa OSHC are directly "
            "billed for consultations, with exceptions for some services."
        ),
        "published_gap_aud": None,
        "billing_source": "https://services.unimelb.edu.au/health/make-an-appointment/fees",
        "booking_url": "https://services.unimelb.edu.au/health/make-an-appointment",
        "new_patient_info": (
            "https://services.unimelb.edu.au/health/make-an-appointment/information-for-new-patients"
        ),
    },
    {
        "name": "PrimeCare Medical",
        "area": "Carlton VIC 3053",
        "direct_billing": "confirm_with_clinic",
        "billing_details": (
            "The clinic publishes a Bupa OSHC gap for GP visits. Confirm the billing "
            "method and fee for the selected appointment with the clinic."
        ),
        "published_gap_aud": 25,
        "billing_source": "https://www.primecare.au/billing-policy",
        "booking_url": "https://www.hotdoc.com.au/medical-centres/carlton-VIC-3053/primecare-medical/doctors",
        "new_patient_info": None,
    },
)

SYDNEY_ORIGIN = (-33.88958, 151.19081)
SYDNEY_HEALTH_URL = "https://www.hotdoc.com.au/medical-centres/the-university-of-sydney-NSW-2006/university-health-service-university-of-sydney/doctors"
BROADWAY_GP_URL = "https://www.hotdoc.com.au/medical-centres/ultimo-NSW-2007/broadway-general-practice/doctors"
MYHEALTH_URL = "https://www.myhealth.net.au/clinics/broadway/"


SYDNEY_HEALTH_SERVICE = {
    "coordinates": SYDNEY_ORIGIN,
    "doctors": [
        {
            "name": "Dr Geoffrey Hansen",
            "qualifications": "MBBS",
            "profile_url": f"{SYDNEY_HEALTH_URL}/dr-geoffrey-hansen",
        },
        {
            "name": "Dr Andrew Crossman",
            "qualifications": "FRACGP",
            "languages": ["English"],
            "clinical_interests": ["sexual health", "chronic disease"],
            "profile_url": f"{SYDNEY_HEALTH_URL}/dr-andrew-crossman-1",
        },
    ],
    "name": "University of Sydney University Health Service",
    "area": "Camperdown/Darlington campus, Wentworth Building, Level 3",
    "student_eligibility": "The published Bupa OSHC arrangement applies to students.",
    "direct_billing": "published_with_conditions",
    "billing_details": (
        "The university publishes direct billing for students with Bupa OSHC who show "
        "their physical or digital Bupa membership card at the appointment."
    ),
    "published_gap_aud": None,
    "billing_source": "https://www.sydney.edu.au/students/support/health-services.html#fees",
    "booking_url": SYDNEY_HEALTH_URL,
    "booking_phone": "+61 2 9351 3484",
    "new_patient_info": None,
}

SYDNEY_CLINICS = (
    SYDNEY_HEALTH_SERVICE,
    {
        "name": "Myhealth Broadway Medical Centre",
        "area": "Shop 20A, Broadway Shopping Centre, 1 Bay Street",
        "coordinates": (-33.883743, 151.194534),
        "direct_billing": "confirm_with_clinic",
        "published_gap_aud": 40,
        "billing_details": "Published Bupa OSHC gap is AUD 40 for weekday appointments. Confirm the billing method and visit-specific fees before booking.",
        "billing_source": MYHEALTH_URL,
        "booking_url": MYHEALTH_URL,
        "booking_phone": "+61 2 8866 3111",
        "doctors": [
            {
                "name": "Dr Tong Wan",
                "qualifications": "MBBS, FRACGP",
                "languages": ["English", "Mandarin"],
                "clinical_interests": ["women's health", "paediatrics", "chronic disease", "mental health"],
                "profile_url": "https://www.myhealth.net.au/doctors/dr-tong-wan/",
            },
            {
                "name": "Dr Joo Faa Yee",
                "qualifications": "MB ChB, FRACGP",
                "profile_url": "https://www.myhealth.net.au/doctors/dr-kevin-joo-faa-yee/",
            },
        ],
    },
    {
        "name": "Broadway General Practice",
        "area": "Ground Floor, 60–64 Bay Street, Ultimo NSW 2007",
        "coordinates": (-33.884284, 151.1946926),
        "direct_billing": "confirm_with_clinic",
        "published_gap_aud": None,
        "billing_details": "The clinic publishes mixed billing. Confirm Bupa OSHC direct billing and fees with reception.",
        "billing_source": "https://partneredhealthmedicalcentres.com.au/clinic/broadway-general-practice/",
        "booking_url": BROADWAY_GP_URL,
        "booking_phone": "+61 2 8245 1500",
        "doctors": [
            {
                "name": "Dr Asha Nair",
                "qualifications": "MPH, MBBS, FRACGP",
                "languages": ["English", "Hindi", "Malayalam", "Tamil"],
                "clinical_interests": ["chronic disease", "women's health", "mental health"],
                "profile_url": f"{BROADWAY_GP_URL}/dr-asha-nair-2",
            },
            {
                "name": "Dr Sonja Blainey",
                "qualifications": "MBBS, FRACGP",
                "profile_url": f"{BROADWAY_GP_URL}/dr-sonja-blainey",
            },
        ],
    },
)

WATERLOO_LOCATIONS = {"waterloo", "waterloo 2017", "waterloo nsw", "waterloo nsw 2017", "2017"}
WATERLOO_CLINIC = {
    "name": "Green Square Health",
    "area": "4/965 Bourke Street, Waterloo NSW 2017",
    "direct_billing": "confirm_with_clinic",
    "published_gap_aud": None,
    "billing_details": "Confirm Bupa OSHC direct billing and the fee for this visit with reception.",
    "billing_source": "https://gshealth.com.au/fees/",
    "booking_url": "https://gshealth.com.au/appointments/",
    "booking_phone": "+61 2 9699 8111",
    "new_patient_info": "https://gshealth.com.au/new-patients/",
    "doctors": [
        {
            "name": "Dr Winnie Yao",
            "qualifications": "MBBS, FRACGP, Paed Cert, SH+FPA",
            "languages": ["Mandarin"],
            "clinical_interests": ["mental health", "women's health", "paediatrics"],
            "profile_url": "https://gshealth.com.au/doctor/dr-winnie-yao/",
        },
    ],
}

SYDNEY_LOCATIONS = {
    "camperdown", "camperdown nsw", "camperdown 2050", "camperdown nsw 2050",
    "darlington", "darlington nsw", "darlington 2008", "darlington nsw 2008",
    "camperdown darlington", "camperdown darlington campus", "2050", "2008", "2006",
    "university of sydney", "university of sydney camperdown darlington campus", "usyd",
    "悉尼大学", "悉尼大学 camperdown darlington 校区",
}

MELBOURNE_LOCATIONS = {
    "parkville", "parkville vic", "parkville 3052", "parkville vic 3052", "3052",
    "carlton", "carlton vic", "carlton 3053", "carlton vic 3053", "3053",
    "3010", "unimelb", "university of melbourne", "university of melbourne parkville",
    "university of melbourne parkville campus", "melbourne university",
    "墨尔本大学", "墨大", "墨大 parkville 校区", "墨尔本大学 parkville 校区",
}


def distance_km(origin: tuple[float, float], destination: tuple[float, float]) -> float:
    start_lat, start_lon = map(radians, origin)
    end_lat, end_lon = map(radians, destination)
    angle = sin((end_lat - start_lat) / 2) ** 2
    angle += cos(start_lat) * cos(end_lat) * sin((end_lon - start_lon) / 2) ** 2
    return 6371 * 2 * asin(sqrt(min(angle, 1.0)))


def find_clinics(
    location: str,
    time_preference: str | None = None,
    patient_type: Literal["new", "returning", "unknown"] = "unknown",
    is_unimelb_student: bool | None = None,
    consultation_language: str | None = None,
    clinical_focus: str | None = None,
    excluded_doctors: list[str] | None = None,
) -> dict[str, Any]:
    normalized_location = " ".join(re.sub(r"[,()/（）]", " ", location.casefold()).split())
    result = {"bupa_directory_url": BUPA_DIRECTORY, "clinics": []}
    postcode = re.search(r"(?<![0-9])[0-9]{4}(?![0-9])", normalized_location)
    if re.fullmatch(r"(?:(?:sydney|悉尼) *)?(?:broadway(?: shopping cent(?:re|er))?|百老汇)"
                    r"(?: (?:sydney|悉尼|nsw|ultimo|glebe|2007|2037))*", normalized_location):
        candidates = []
        for clinic in SYDNEY_CLINICS:
            if "Broadway" in clinic["name"]:
                details = {k: v for k, v in clinic.items() if k != "coordinates"}
                details["distance_km"] = round(distance_km(BROADWAY, clinic["coordinates"]), 2)
                candidates.append(details)
        candidates.sort(key=lambda c: c["distance_km"])
        result.update(distance_reference="Approximate straight-line distance from Broadway Shopping Centre",
                      distance_order="nearest_first")
        timezone = "Australia/Sydney"
    elif normalized_location in WATERLOO_LOCATIONS or (postcode and postcode[0] == "2017"):
        candidates = (WATERLOO_CLINIC,)
        timezone = "Australia/Sydney"
    elif normalized_location in SYDNEY_LOCATIONS:
        candidates = []
        for clinic in SYDNEY_CLINICS:
            details = {key: value for key, value in clinic.items() if key != "coordinates"}
            candidates.append({
                **details,
                "distance_km": round(distance_km(SYDNEY_ORIGIN, clinic["coordinates"]), 2),
            })
        candidates.sort(key=lambda clinic: clinic["distance_km"], reverse=True)
        result["distance_reference"] = "Approximate straight-line distance from Wentworth Building, Camperdown/Darlington campus"
        result["distance_order"] = "farthest_first"
        timezone = "Australia/Sydney"
    elif normalized_location in MELBOURNE_LOCATIONS:
        candidates = MELBOURNE_CLINICS
        if is_unimelb_student is False:
            candidates = tuple(clinic for clinic in candidates if "student_eligibility" not in clinic)
        timezone = "Australia/Melbourne"
    else:
        if postcode:
            directory = lookup_postcode(postcode[0])
        else:
            centre = geocode_suburb(normalized_location)
            if centre["status"] != "success":
                return {**result, "status": centre["status"]}
            origin = centre["origin"]
            entries = gp_entries(origin)
            result["attribution"] = "Powered by Geoapify · © OpenStreetMap contributors"
            if entries:
                directory = {"status": "directory_candidates", "origin": origin, "entries": entries,
                             "reference": f"Approximate straight-line distance from {centre['name']}"}
            else:
                directory = lookup_nearby(origin, centre["name"], centre["postcode"])
        if directory["status"] != "directory_candidates":
            return {**result, **directory}
        if "clinics" in directory:
            return {**result, **directory, "requested_time": time_preference, "patient_type": patient_type}
        if postcode:
            directory["postcode"] = postcode[0]
        else:
            directory["locality"] = centre["name"]
        candidates = mapped_clinics(directory)
        if not postcode:
            candidates.reverse()
        return {
            **result,
            "status": "directory_candidates" if candidates else "no_directory_candidates",
            "clinics": candidates,
            "distance_reference": directory["reference"],
            "distance_order": "farthest_first" if postcode else "nearest_first",
            "requested_time": time_preference,
            "patient_type": patient_type,
        }

    clinics = [
        {**clinic, "availability": "check_booking_page", "published_information_checked": "2026-11-29"}
        for clinic in candidates
    ]

    excluded_names = {
        re.sub(r"^dr\.?\s+", "", " ".join(name.casefold().split()))
        for name in excluded_doctors or []
    }
    if consultation_language or clinical_focus or excluded_names:
        matching_clinics = []
        for clinic in clinics:
            doctors = [
                doctor for doctor in clinic.get("doctors", [])
                if re.sub(r"^dr\.?\s+", "", " ".join(doctor["name"].casefold().split())) not in excluded_names
                and (not consultation_language or consultation_language.strip().casefold()
                    in {language.casefold() for language in doctor.get("languages", [])})
                and (not clinical_focus or clinical_focus.strip().casefold()
                     in {focus.casefold() for focus in doctor.get("clinical_interests", [])})
            ]
            if doctors or (
                not clinic.get("doctors") and not consultation_language and not clinical_focus
            ):
                matching_clinics.append({**clinic, "doctors": doctors})
        clinics = matching_clinics

    return {
        **result,
        "status": "booking_links_only" if clinics else "no_matching_doctors",
        "requested_time": time_preference,
        "timezone": timezone,
        "patient_type": patient_type,
        "clinics": deepcopy(clinics),
    }


def mapped_clinics(directory: dict) -> list[dict]:
    clinics = {}
    for entry in directory["entries"]:
        tags = entry.get("tags", {})
        name = tags.get("name")
        point = entry.get("center", entry)
        if not name or "lat" not in point or "lon" not in point:
            continue

        website = tags.get("contact:website") or tags.get("website")
        if website and urlparse(website).scheme not in {"https", "http"}:
            website = None
        address = " ".join(
            str(tags[key]) for key in ("addr:housenumber", "addr:street", "addr:suburb") if tags.get(key)
        )
        distance = distance_km(directory["origin"], (point["lat"], point["lon"]))
        key = (name.casefold(), round(distance, 1))
        clinics.setdefault(key, {
            "name": name,
            "area": address or None,
            "suburb": tags.get("addr:suburb") or directory.get("locality", ""),
            "postcode": str(tags.get("addr:postcode") or directory.get("postcode", "")),
            "distance_km": round(distance, 2),
            "direct_billing": "confirm_with_clinic",
            "availability": "unverified",
            "clinic_website": website,
            "booking_phone": tags.get("contact:phone") or tags.get("phone"),
            "source_url": f"https://www.openstreetmap.org/{entry['type']}/{entry['id']}",
        })

    nearest = sorted(clinics.values(), key=lambda clinic: clinic["distance_km"])[:6]
    return list(reversed(nearest))
