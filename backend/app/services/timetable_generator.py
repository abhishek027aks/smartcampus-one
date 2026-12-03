from collections import Counter
from datetime import datetime, time, timedelta

from fastapi import HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.models import Room, Section, Subject, Teacher, TeacherSection, TeacherSubject, Timetable


class GenerationInput(BaseModel):
    section_id: int = Field(gt=0)
    lessons_per_subject: int = Field(default=2, ge=1, le=10)
    start_time: time = time(9)
    end_time: time = time(15)
    lesson_minutes: int = Field(default=60, ge=30, le=180)
    last_weekday: int = Field(default=5, ge=1, le=7)


def generate_schedule(db: Session, college_id: int, options: GenerationInput) -> list[Timetable]:
    section = db.query(Section).filter_by(id=options.section_id, college_id=college_id, is_active=True).first()
    if not section:
        raise HTTPException(status_code=404, detail="Active section not found.")
    if (options.start_time.tzinfo or options.end_time.tzinfo or options.start_time.second
            or options.end_time.second or options.start_time.microsecond or options.end_time.microsecond):
        raise HTTPException(status_code=422, detail="Enter local times in hours and minutes.")

    start = datetime.combine(datetime.min.date(), options.start_time)
    end = datetime.combine(datetime.min.date(), options.end_time)
    duration = timedelta(minutes=options.lesson_minutes)
    periods = (end - start) // duration
    if periods <= 0:
        raise HTTPException(status_code=422, detail="The scheduling window must fit at least one lesson.")

    subjects = db.query(Subject).filter_by(
        college_id=college_id, course_id=section.course_id, semester=section.semester, is_active=True,
    ).order_by(Subject.id).all()
    if not subjects:
        raise HTTPException(status_code=409, detail="No active subjects match the section's course and semester.")

    assignments = db.query(TeacherSubject.subject_id, Teacher.id).join(
        Teacher, Teacher.id == TeacherSubject.teacher_id,
    ).join(TeacherSection, TeacherSection.teacher_id == Teacher.id).filter(
        TeacherSection.section_id == section.id, Teacher.college_id == college_id, Teacher.is_active.is_(True),
        TeacherSubject.subject_id.in_([subject.id for subject in subjects]),
    ).order_by(Teacher.id).all()
    rooms = db.query(Room).filter(
        Room.college_id == college_id, Room.is_active.is_(True), Room.capacity >= section.capacity,
    ).order_by(Room.is_lab, Room.capacity, Room.id).all()
    bookings = db.query(Timetable).filter_by(college_id=college_id, is_active=True).all()
    counts = Counter(entry.subject_id for entry in bookings if entry.section_id == section.id)
    required = [
        (subject, [teacher_id for subject_id, teacher_id in assignments if subject_id == subject.id],
         [room.id for room in rooms if room.is_lab or subject.subject_type.lower() != "lab"])
        for subject in subjects if counts[subject.id] < options.lessons_per_subject
    ]
    required.sort(key=lambda item: len(item[1]) * len(item[2]))
    created = []
    for subject, teachers, available_rooms in required:
        for _ in range(options.lessons_per_subject - counts[subject.id]):
            entry = next(available_entries(
                bookings, college_id, section.id, subject.id, teachers, available_rooms,
                start, duration, periods, options.last_weekday,
            ), None)
            if entry is None:
                raise HTTPException(status_code=409, detail=(
                    f"No available slot for {subject.code}. Check its teacher assignments, "
                    "available rooms, and scheduling window."
                ))
            bookings.append(entry)
            created.append(entry)
    db.add_all(created)
    db.flush()
    return created


def available_entries(bookings, college_id, section_id, subject_id, teachers, rooms,
                      start, duration, periods, last_weekday):
    for period in range(periods):
        begins = (start + period * duration).time()
        ends = (start + (period + 1) * duration).time()
        for day in range(1, last_weekday + 1):
            overlaps = [item for item in bookings if item.day_of_week == day
                        and item.start_time < ends and item.end_time > begins]
            if any(item.section_id == section_id for item in overlaps):
                continue
            occupied_teachers = {item.teacher_id for item in overlaps}
            occupied_rooms = {item.room_id for item in overlaps}
            teacher = next((item for item in teachers if item not in occupied_teachers), None)
            room = next((item for item in rooms if item not in occupied_rooms), None)
            if teacher is not None and room is not None:
                yield Timetable(
                    college_id=college_id, section_id=section_id, subject_id=subject_id,
                    teacher_id=teacher, room_id=room, day_of_week=day,
                    start_time=begins, end_time=ends, period_number=period + 1,
                )
