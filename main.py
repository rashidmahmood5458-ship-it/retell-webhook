from flask import Flask, request, jsonify
from pymongo import MongoClient
from datetime import datetime
import os
from dotenv import load_dotenv

load_dotenv()

app = Flask(__name__)

# ============================================
# MONGODB CONNECTION
# ============================================

MONGODB_URL = os.getenv('MONGODB_URL', 'mongodb://localhost:27017/studio-smiles')

try:
    client = MongoClient(MONGODB_URL)
    db = client.get_database()
    bookings_collection = db['bookings']
    print("✅ MongoDB connected")
except Exception as e:
    print(f"❌ MongoDB error: {e}")
    bookings_collection = None

# ============================================
# HEALTH CHECK
# ============================================

@app.route('/api/health', methods=['GET'])
def health():
    return jsonify({
        "success": True,
        "message": "Retell webhook receiver is running",
        "timestamp": datetime.now().isoformat()
    })

# ============================================
# RETELL WEBHOOK - Receive booking data
# ============================================

@app.route('/api/retell-webhook', methods=['POST'])
def retell_webhook():
    try:
        data = request.json
        
        call_id = data.get('call_id')
        phone_number = data.get('phone_number')
        transcript = data.get('transcript', '')
        duration_ms = data.get('duration_ms', 0)
        recording_url = data.get('recording_url')
        custom_data = data.get('custom_data', {})
        
        print(f"📞 Received from Retell: {call_id}")
        
        # Extract booking details
        booking_details = extract_booking_details(transcript, custom_data)
        
        # Create booking document
        booking = {
            "retellCallId": call_id,
            "patientName": booking_details.get('name', 'Unknown'),
            "patientPhone": phone_number,
            "patientEmail": booking_details.get('email', 'N/A'),
            "appointmentDate": booking_details.get('date', 'Not specified'),
            "appointmentTime": booking_details.get('time', 'Not specified'),
            "serviceType": booking_details.get('service', 'General Dentistry'),
            "transcript": transcript,
            "callDuration": int(duration_ms / 1000),
            "recordingUrl": recording_url,
            "status": "confirmed",
            "createdAt": datetime.now()
        }
        
        # Save to MongoDB
        if bookings_collection:
            result = bookings_collection.insert_one(booking)
            print(f"✅ Booking saved: {result.inserted_id}")
            return jsonify({
                "success": True,
                "bookingId": str(result.inserted_id),
                "message": "Booking received and saved"
            }), 200
        else:
            return jsonify({
                "success": False,
                "error": "Database not connected"
            }), 500
            
    except Exception as e:
        print(f"❌ Error: {e}")
        return jsonify({
            "success": False,
            "error": str(e)
        }), 500

# ============================================
# GET ALL BOOKINGS
# ============================================

@app.route('/api/bookings', methods=['GET'])
def get_bookings():
    try:
        if not bookings_collection:
            return jsonify({"success": False, "error": "Database not connected"}), 500
            
        bookings = list(bookings_collection.find().sort('createdAt', -1).limit(100))
        
        # Convert ObjectId to string
        for booking in bookings:
            booking['_id'] = str(booking['_id'])
            
        return jsonify({
            "success": True,
            "total": len(bookings),
            "bookings": bookings
        }), 200
    except Exception as e:
        return jsonify({
            "success": False,
            "error": str(e)
        }), 500

# ============================================
# GET SINGLE BOOKING
# ============================================

@app.route('/api/bookings/<booking_id>', methods=['GET'])
def get_booking(booking_id):
    try:
        from bson import ObjectId
        
        if not bookings_collection:
            return jsonify({"success": False, "error": "Database not connected"}), 500
            
        booking = bookings_collection.find_one({"_id": ObjectId(booking_id)})
        
        if not booking:
            return jsonify({"success": False, "error": "Booking not found"}), 404
            
        booking['_id'] = str(booking['_id'])
        
        return jsonify({
            "success": True,
            "booking": booking
        }), 200
    except Exception as e:
        return jsonify({
            "success": False,
            "error": str(e)
        }), 500

# ============================================
# GET ANALYTICS
# ============================================

@app.route('/api/analytics', methods=['GET'])
def analytics():
    try:
        if not bookings_collection:
            return jsonify({"success": False, "error": "Database not connected"}), 500
            
        total = bookings_collection.count_documents({})
        confirmed = bookings_collection.count_documents({"status": "confirmed"})
        pending = bookings_collection.count_documents({"status": "pending"})
        
        return jsonify({
            "success": True,
            "summary": {
                "totalBookings": total,
                "confirmedBookings": confirmed,
                "pendingBookings": pending,
                "conversionRate": f"{(confirmed/total*100):.1f}%" if total > 0 else "0%"
            }
        }), 200
    except Exception as e:
        return jsonify({
            "success": False,
            "error": str(e)
        }), 500

# ============================================
# DELETE BOOKING
# ============================================

@app.route('/api/bookings/<booking_id>', methods=['DELETE'])
def delete_booking(booking_id):
    try:
        from bson import ObjectId
        
        if not bookings_collection:
            return jsonify({"success": False, "error": "Database not connected"}), 500
            
        result = bookings_collection.delete_one({"_id": ObjectId(booking_id)})
        
        if result.deleted_count == 0:
            return jsonify({"success": False, "error": "Booking not found"}), 404
            
        return jsonify({
            "success": True,
            "message": "Booking deleted"
        }), 200
    except Exception as e:
        return jsonify({
            "success": False,
            "error": str(e)
        }), 500

# ============================================
# EXTRACT BOOKING DETAILS
# ============================================

def extract_booking_details(transcript, custom_data):
    # If custom data provided
    if custom_data and 'booking' in custom_data:
        return {
            'name': custom_data['booking'].get('name', 'Unknown'),
            'email': custom_data['booking'].get('email', 'N/A'),
            'date': custom_data['booking'].get('date', 'Not specified'),
            'time': custom_data['booking'].get('time', 'Not specified'),
            'service': custom_data['booking'].get('service', 'General Dentistry'),
        }
    
    # Parse from transcript
    import re
    
    name = 'Unknown'
    email = 'N/A'
    date = 'Not specified'
    time = 'Not specified'
    service = 'General Dentistry'
    
    transcript_lower = transcript.lower()
    
    # Extract name
    name_match = re.search(r'(?:name is|my name is|i\'m|i am)\s+([A-Za-z\s]+?)(?:\.|,|$)', transcript_lower)
    if name_match:
        name = name_match.group(1).strip().title()
    
    # Extract email
    email_match = re.search(r'([a-zA-Z0-9._-]+@[a-zA-Z0-9._-]+\.[a-zA-Z0-9_-]+)', transcript)
    if email_match:
        email = email_match.group(1)
    
    # Extract date
    date_match = re.search(r'(monday|tuesday|wednesday|thursday|friday|saturday|sunday|tomorrow)', transcript_lower)
    if date_match:
        date = date_match.group(1).title()
    
    # Extract time
    time_match = re.search(r'(\d{1,2}(?::\d{2})?\s*(?:am|pm|AM|PM))', transcript)
    if time_match:
        time = time_match.group(1)
    
    # Extract service
    service_match = re.search(r'(whitening|implant|cleaning|crown|veneer|bonding|emergency|checkup|filling)', transcript_lower)
    if service_match:
        service = service_match.group(1).title()
    
    return {
        'name': name,
        'email': email,
        'date': date,
        'time': time,
        'service': service
    }

# ============================================
# ERROR HANDLER
# ============================================

@app.errorhandler(404)
def not_found(error):
    return jsonify({
        "success": False,
        "error": "Route not found"
    }), 404

@app.errorhandler(500)
def server_error(error):
    return jsonify({
        "success": False,
        "error": "Internal server error"
    }), 500

# ============================================
# START SERVER
# ============================================

if __name__ == '__main__':
    port = int(os.getenv('PORT', 5000))
    print(f"""
╔════════════════════════════════════════╗
║  🔌 RETELL WEBHOOK RECEIVER (PYTHON)   ║
║  Port: {port}                            ║
║  Status: Running ✅                    ║
╚════════════════════════════════════════╝
    """)
    app.run(host='0.0.0.0', port=port, debug=False)
