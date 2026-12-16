# HBPL examination enrollment flow

```mermaid
flowchart TD
    A[Student visits examination portal] --> B{Student account exists?}
    B -- No --> C[Register once and verify email]
    B -- Yes --> D[Sign in]
    C --> D
    D --> E[Complete or update reusable student profile]
    E --> F[Choose session]
    F --> G[Choose an open, eligible examination]
    G --> H[Review exam details and enrollment form]
    H --> I[Submit enrollment and payment if required]
    I --> J[Exam-specific application number issued]
    J --> K[Admin reviews this exam's enrollment]
    K --> L{Approved?}
    L -- No --> M[Request correction, reject, or await review]
    M --> H
    L -- Yes --> N[Assign exam centre]
    N --> O[Admin configures rooms and desks for this exam and centre]
    O --> P[Generate seating draft from approved enrollments]
    P --> Q[Review and correct seats; validate all candidates]
    Q --> R[Publish seating plan]
    R --> S[Publish admit cards for this exam]
    S --> T[Student downloads exam-specific admit card]
    T --> U[Template shows student, exam schedule, centre, address, room, desk, seat]
    U --> V[Exam takes place]
    V --> W[Admin enters or imports results for this exam]
    W --> X[Admin publishes results for this exam]
    X --> Y[Student selects session, then exam]
    Y --> Z[Enter that enrollment's application number and date of birth]
    Z --> AA[View published result and available documents]

    subgraph One reusable student account
      C
      D
      E
    end
    subgraph Separate record for every exam
      G
      H
      I
      J
      K
      N
      O
      P
      Q
      R
      S
      W
      X
    end
```

Each enrollment belongs to one student and one examination. Its application number is unique to that enrollment and serves as the roll number for its seating, admit card, and result. A student's profile is reused across exams; enrollment, centre, seating, publication, and result records remain exam-specific.
