import io
import os
import qrcode
from PIL import Image
from django.core.files.base import ContentFile
from django.conf import settings
from reportlab.lib.pagesizes import letter
from reportlab.lib import colors
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, Image as RLImage
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import inch

def generate_ticket_qr_code(ticket):
    """Generates a high-contrast QR code image and saves it to ticket.qr_code_image."""
    payload = ticket.generate_qr_payload()
    
    qr = qrcode.QRCode(
        version=1,
        error_correction=qrcode.constants.ERROR_CORRECT_H,
        box_size=10,
        border=2,
    )
    qr.add_data(payload)
    qr.make(fit=True)
    
    img = qr.make_image(fill_color="#0F172A", back_color="#FFFFFF")
    
    buffer = io.BytesIO()
    img.save(buffer)
    file_name = f"qr_{ticket.ticket_id}.png"
    
    ticket.qr_code_image.save(file_name, ContentFile(buffer.getvalue()), save=False)
    buffer.close()
    return ticket.qr_code_image


def generate_ticket_pdf(ticket):
    """Generates a high-quality, printable PDF ticket using ReportLab."""
    buffer = io.BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=letter,
        rightMargin=40,
        leftMargin=40,
        topMargin=40,
        bottomMargin=40
    )
    
    elements = []
    styles = getSampleStyleSheet()
    
    # Custom Brand Styles
    title_style = ParagraphStyle(
        'TicketTitle',
        parent=styles['Heading1'],
        fontName='Helvetica-Bold',
        fontSize=24,
        leading=28,
        textColor=colors.HexColor('#0F172A'),
        spaceAfter=6
    )
    
    subtitle_style = ParagraphStyle(
        'TicketSubtitle',
        parent=styles['Normal'],
        fontName='Helvetica',
        fontSize=12,
        leading=16,
        textColor=colors.HexColor('#64748B'),
        spaceAfter=15
    )

    label_style = ParagraphStyle(
        'TicketLabel',
        parent=styles['Normal'],
        fontName='Helvetica-Bold',
        fontSize=10,
        textColor=colors.HexColor('#64748B'),
        leading=12
    )

    val_style = ParagraphStyle(
        'TicketVal',
        parent=styles['Normal'],
        fontName='Helvetica-Bold',
        fontSize=13,
        textColor=colors.HexColor('#0F172A'),
        leading=16
    )
    
    event = ticket.event
    venue = event.venue
    
    # Header Section
    header_data = [
        [
            Paragraph("<b>AURA</b> <font color='#6366F1'>PASS</font>", title_style),
            Paragraph(f"<b>ORDER:</b> {ticket.booking.booking_reference}", ParagraphStyle('Right', parent=val_style, alignment=2))
        ]
    ]
    header_table = Table(header_data, colWidths=[4.0*inch, 3.0*inch])
    header_table.setStyle(TableStyle([
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 10),
    ]))
    elements.append(header_table)
    elements.append(Spacer(1, 10))
    
    # Main Event Banner Box
    event_info_data = [
        [Paragraph(f"<b>{event.title}</b>", title_style)],
        [Paragraph(f"Organized by: <b>{event.organizer.company_name or event.organizer.get_display_name()}</b>", subtitle_style)],
    ]
    event_table = Table(event_info_data, colWidths=[7.0*inch])
    event_table.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, -1), colors.HexColor('#F8FAFC')),
        ('PADDING', (0, 0), (-1, -1), 15),
        ('ROUNDEDCORNERS', [6, 6, 6, 6]),
        ('BOX', (0, 0), (-1, -1), 1, colors.HexColor('#E2E8F0')),
    ]))
    elements.append(event_table)
    elements.append(Spacer(1, 15))
    
    # Ensure QR exists
    if not ticket.qr_code_image:
        generate_ticket_qr_code(ticket)
        ticket.save()

    qr_img_path = ticket.qr_code_image.path if ticket.qr_code_image and os.path.exists(ticket.qr_code_image.path) else None
    
    # Details Grid
    seat_str = f"Row {ticket.seat.row_label}, Seat {ticket.seat.seat_number}" if ticket.seat else "General Admission"
    date_str = event.event_date.strftime("%A, %B %d, %Y")
    time_str = event.event_date.strftime("%I:%M %p UTC")
    
    left_details = [
        [Paragraph("DATE & TIME", label_style)],
        [Paragraph(f"{date_str}<br/>{time_str}", val_style)],
        [Spacer(1, 8)],
        [Paragraph("VENUE & LOCATION", label_style)],
        [Paragraph(f"{venue.name}<br/><font color='#64748B'>{venue.address}, {venue.city}</font>", val_style)],
        [Spacer(1, 8)],
        [Paragraph("ATTENDEE NAME", label_style)],
        [Paragraph(ticket.attendee_name or ticket.booking.billing_name, val_style)],
        [Spacer(1, 8)],
        [Paragraph("TIER & SEAT ALLOCATION", label_style)],
        [Paragraph(f"<b>{ticket.tier.name}</b> (${ticket.price_paid})<br/><b>{seat_str}</b>", val_style)],
    ]
    left_table = Table(left_details, colWidths=[4.6*inch])
    
    # Right QR Box
    right_details = []
    if qr_img_path:
        right_details.append([RLImage(qr_img_path, width=2.0*inch, height=2.0*inch)])
    right_details.append([Paragraph(f"<font size=8 color='#64748B'>SCAN AT GATE ENTRY</font><br/><b>TICKET #{ticket.short_id}</b>", ParagraphStyle('QRLabel', parent=val_style, alignment=1, fontSize=9))])
    
    right_table = Table(right_details, colWidths=[2.4*inch])
    right_table.setStyle(TableStyle([
        ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('BACKGROUND', (0, 0), (-1, -1), colors.HexColor('#F8FAFC')),
        ('BOX', (0, 0), (-1, -1), 1, colors.HexColor('#E2E8F0')),
        ('PADDING', (0, 0), (-1, -1), 10),
    ]))
    
    content_table = Table([[left_table, right_table]], colWidths=[4.6*inch, 2.4*inch])
    content_table.setStyle(TableStyle([
        ('VALIGN', (0, 0), (-1, -1), 'TOP'),
    ]))
    elements.append(content_table)
    elements.append(Spacer(1, 20))
    
    # Security Footer & Terms
    security_text = (
        f"<font size=7 color='#94A3B8'>Ticket Hash: {ticket.security_hash}<br/>"
        "Security Notice: This digital ticket is unique and verifiable. Unauthorized duplication or resale voids admission. "
        "Please present a valid photo ID matching the attendee name upon entry.</font>"
    )
    elements.append(Paragraph(security_text, ParagraphStyle('Footer', parent=styles['Normal'], alignment=1)))
    
    doc.build(elements)
    buffer.seek(0)
    return buffer
